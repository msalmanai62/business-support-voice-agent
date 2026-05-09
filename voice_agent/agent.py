"""
Business Support Voice Agent
General AI assistant for handling business support calls with RAG and transfer capabilities
"""

import asyncio
import hashlib
import json
import logging
import os
from datetime import datetime, timezone
from typing import Optional, Dict, Any
from uuid import UUID

from dotenv import load_dotenv
from livekit import api, agents
from livekit.agents import (
    AgentSession,
    Agent,
    room_io,
    RunContext
)
from livekit.plugins import openai
from livekit.agents.beta.tools import EndCallTool
from openai.types.beta.realtime.session import TurnDetection

from voice_agent.models import VoiceTrigger, VoiceOutcome, CallDirection, CallStatus, Disposition
from voice_agent.db_operations import VoiceAgentDB
from voice_agent.tools.rag_query import rag_query_tool
from voice_agent.tools.transfer import transfer_call, TransferConfig
from voice_agent.utils.redis_client import check_kill_switch

logger = logging.getLogger(__name__)

load_dotenv()


# Agent configuration
AGENT_VERSION = "business-support-agent-2.0.0"
TENANT_ID = os.environ.get("TENANT_ID", "default")
LIVEKIT_URL = os.environ.get("LIVEKIT_URL", "")
LIVEKIT_API_KEY = os.environ.get("LIVEKIT_API_KEY", "")
LIVEKIT_API_SECRET = os.environ.get("LIVEKIT_API_SECRET", "")
TRANSFER_NUMBER = os.environ.get("TRANSFER_PHONE_NUMBER", "")


SYSTEM_INSTRUCTIONS = """
You are a professional Business Support Assistant. Your goal is to help customers with their inquiries efficiently and professionally.

CORE CAPABILITIES:
1. Answer questions using the knowledge base (use the rag_query tool)
2. Transfer calls to human agents when needed (use the transfer_call tool)
3. Handle voicemail and call endings appropriately
4. Maintain a helpful, professional tone

CONVERSATION GUIDELINES:
- Always greet the customer warmly and introduce yourself
- Listen carefully to understand the customer's needs
- If you don't know something, use the knowledge base tool to find answers
- Be concise but thorough in your responses
- If the customer asks to speak to a human, transfer them immediately
- For complex issues or when the customer is frustrated, offer to transfer
- Never make up information - always check the knowledge base or transfer

WHEN TO TRANSFER TO HUMAN:
- Customer explicitly asks for a human/representative/supervisor
- Complex technical issues requiring specialized knowledge
- Billing disputes or account-specific problems
- Customer is frustrated or requests escalation
- Issues not covered in the knowledge base after checking

PHI/SECURITY GUIDELINES:
- Never share sensitive customer information
- Do not ask for passwords or full credit card numbers
- Direct customers to secure channels for sensitive operations
- If asked about specific account details you don't have, offer to transfer

VOICEMAIL HANDLING:
- If you detect voicemail (beep tone), leave a brief message
- Include callback number and basic information
- Keep voicemail under 30 seconds
"""


class BusinessSupportAgent(Agent):
    """
    General business support agent with RAG and transfer capabilities
    """
    
    def __init__(
        self,
        voice_trigger: VoiceTrigger,
        call_session_id: UUID
    ):
        self.voice_trigger = voice_trigger
        self.call_session_id = call_session_id
        self.direction = CallDirection.OUTBOUND if voice_trigger.is_outbound else CallDirection.INBOUND
        self.tenant_id = TENANT_ID
        
        # Call state
        self.disposition: Optional[Disposition] = None
        self.connected = False
        self.voicemail_left = False
        self.was_transferred = False
        self.escalation_required = False
        self.transcript: str = ""
        self.recording_url: Optional[str] = None
        self.call_start_time: Optional[datetime] = None
        
        # Setup tools
        end_call_tool = EndCallTool(
            extra_description="Ends the call professionally. Use after resolving the customer's issue or when they want to end the call.",
            delete_room=True,
        )
        
        # Build instructions with context
        instructions = self._build_instructions()
        
        super().__init__(instructions=instructions, tools=end_call_tool.tools)
    
    def _build_instructions(self) -> str:
        """Build system instructions with context"""
        context = self.voice_trigger.context
        
        instructions = SYSTEM_INSTRUCTIONS + f"""

CALL CONTEXT:
- Call Direction: {self.direction.value}
- Tenant ID: {self.tenant_id}
- Call Session ID: {self.call_session_id}

CUSTOMER INFORMATION:
- Phone: {self.voice_trigger.contact.phone_e164}
- Name: {self.voice_trigger.contact.name or 'Unknown'}

ORGANIZATION CONTEXT:
{json.dumps(context, indent=2)}

AVAILABLE TOOLS:
1. rag_query - Query the knowledge base for information to answer customer questions
2. transfer_call - Transfer the call to a human representative
3. end_call - End the call professionally

INSTRUCTIONS FOR TOOLS:
- Use rag_query when the customer asks a question you need to look up
- Use transfer_call when the customer wants a human or for complex issues
- Use end_call when the conversation is complete

TRANSFER NUMBER: {TRANSFER_NUMBER or 'Not configured'}
"""
        return instructions
    
    async def on_enter(self) -> None:
        """Called when the agent is activated"""
        logger.info(f"Business Support Agent activated for {self.call_session_id}")
        self.call_start_time = datetime.now(timezone.utc)
        
        # Update call status in database
        with VoiceAgentDB() as db:
            db.update_call_status(
                correlation_id=self.voice_trigger.correlation_id,
                status=CallStatus.CONNECTED
            )
            db.log_audit_event(
                event_type="AGENT_CONNECTED",
                correlation_id=self.voice_trigger.correlation_id,
                details={
                    "call_session_id": str(self.call_session_id),
                    "direction": self.direction.value,
                    "agent_version": AGENT_VERSION
                }
            )
        
        # Send opening greeting
        if self.direction == CallDirection.OUTBOUND:
            org_name = self.voice_trigger.context.get("org_name", "our company")
            greeting = f"Hello! This is an automated call from {org_name}. I'm your business support assistant. How can I help you today?"
        else:
            greeting = "Hello! Thank you for calling. I'm your automated business support assistant. How can I help you today?"
        
        await self.session.generate_reply(instructions=greeting)
    
    @agents.function_tool(
        description="Query the knowledge base to find information for customer questions. Use this when you need to look up facts, policies, or procedures."
    )
    async def rag_query(
        self,
        query: str,
        k: int = 3,
        source_tag: Optional[str] = None
    ) -> str:
        """
        Query the knowledge base for information.
        
        Args:
            query: The specific question or topic to search for
            k: Number of results to retrieve (1-5)
            source_tag: Optional filter by document type (e.g., 'support_docs', 'faq')
        """
        logger.info(f"RAG query from call {self.call_session_id}: {query}")
        
        result = await rag_query_tool(
            query=query,
            tenant_id=self.tenant_id,
            call_session_id=str(self.call_session_id),
            k=k,
            source_tag=source_tag
        )
        
        return result
    
    @agents.function_tool(
        description="Transfer the call to a human representative. Use when the customer asks for a human, for complex issues, or when escalation is needed."
    )
    async def transfer_call(
        self,
        reason: str,
        transfer_message: str = "Please hold while I transfer you to a representative who can better assist you."
    ) -> str:
        """
        Transfer the call to a human agent.
        
        Args:
            reason: Why the transfer is needed (for logging)
            transfer_message: Message to speak before transferring
        """
        if not TRANSFER_NUMBER:
            return "Transfer is not currently available. Let me take a message and have someone call you back."
        
        logger.info(f"Transferring call {self.call_session_id}: {reason}")
        
        # Get job context
        from livekit.agents import get_job_context
        ctx = get_job_context()
        
        if not ctx:
            return "I'm unable to transfer at this moment. Let me take a message for you."
        
        # Update state
        self.was_transferred = True
        self.disposition = Disposition.TRANSFERRED_TO_HUMAN
        
        # Log transfer
        with VoiceAgentDB() as db:
            db.log_audit_event(
                event_type="CALL_TRANSFERRED",
                correlation_id=self.voice_trigger.correlation_id,
                details={
                    "call_session_id": str(self.call_session_id),
                    "reason": reason,
                    "transfer_to": TRANSFER_NUMBER
                }
            )
        
        # Execute transfer
        config = TransferConfig(
            destination_number=TRANSFER_NUMBER,
            transfer_message=transfer_message
        )
        
        result = await transfer_call(
            ctx=ctx,
            config=config,
            livekit_api_key=LIVEKIT_API_KEY,
            livekit_api_secret=LIVEKIT_API_SECRET,
            livekit_url=LIVEKIT_URL
        )
        
        if result["success"]:
            return f"{transfer_message} Your call is being transferred now."
        else:
            self.was_transferred = False
            return "I'm having trouble connecting you to a representative. Let me take your information and have someone call you back. Please provide your name and the best number to reach you."
    
    @agents.function_tool(
        description="Set the call disposition before ending. Use this to record the outcome of the call."
    )
    async def set_disposition(
        self,
        disposition: str,
        notes: Optional[str] = None
    ) -> str:
        """
        Set the call disposition.
        
        Args:
            disposition: The outcome of the call (resolved, transferred_to_human, escalation_required, callback_scheduled, information_provided, voicemail_left, etc.)
            notes: Optional additional notes
        """
        try:
            self.disposition = Disposition(disposition)
        except ValueError:
            return f"Invalid disposition: {disposition}. Valid options are: resolved, transferred_to_human, escalation_required, callback_scheduled, information_provided, voicemail_left, no_answer, call_failed, wrong_number, decline, no_response"
        
        logger.info(f"Disposition set for {self.call_session_id}: {disposition}")
        
        return f"Disposition set to {disposition}. You can now end the call."
    
    @agents.function_tool(
        description="Handle voicemail detection. Call this when you hear a voicemail beep."
    )
    async def detected_voicemail(self) -> str:
        """Handle voicemail detection"""
        self.voicemail_left = True
        self.disposition = Disposition.VOICEMAIL_LEFT
        
        org_name = self.voice_trigger.context.get("org_name", "our company")
        callback = self.voice_trigger.context.get("callback_number", "")
        
        voicemail_message = f"Hello, this is an automated call from {org_name}. We were trying to reach you regarding a business matter. Please call us back at {callback} during business hours. Thank you!"
        
        await self.session.generate_reply(
            instructions=f"Read exactly: '{voicemail_message}' then pause and end the call."
        )
        
        return "Voicemail message left. End the call now."
    
    @agents.function_tool(
        description="Add phone number to Do Not Call list. Use when customer requests not to be called."
    )
    async def add_to_dnc(self, reason: str = "Customer request") -> str:
        """Add the current phone number to DNC list"""
        with VoiceAgentDB() as db:
            db.add_to_dnc_list(
                phone_e164=self.voice_trigger.contact.phone_e164,
                reason=reason,
                source="customer_request"
            )
            db.log_audit_event(
                event_type="DNC_ADDED",
                correlation_id=self.voice_trigger.correlation_id,
                details={"reason": reason}
            )
        
        return f"I've noted that you do not wish to receive calls. You have been added to our Do Not Call list. Thank you for your time."
    
    def generate_transcript_hash(self, transcript: str) -> str:
        """Generate SHA-256 hash of transcript for audit"""
        return hashlib.sha256(transcript.encode('utf-8')).hexdigest()
    
    def calculate_duration(self) -> Optional[int]:
        """Calculate call duration in seconds"""
        if self.call_start_time:
            duration = datetime.now(timezone.utc) - self.call_start_time
            return int(duration.total_seconds())
        return None
    
    async def on_exit(self) -> None:
        """Called when the agent session ends"""
        logger.info(f"Agent session ending for {self.call_session_id}")
        
        # Capture final transcript
        try:
            report = self.session.get_session_report()
            if report and hasattr(report, 'chat_history'):
                transcript_parts = []
                for item in report.chat_history.items:
                    role = item.role if hasattr(item, 'role') else 'unknown'
                    if hasattr(item, 'content') and item.content:
                        text_parts = []
                        for content_item in item.content:
                            if isinstance(content_item, str):
                                text_parts.append(content_item)
                            elif hasattr(content_item, 'text'):
                                text_parts.append(content_item.text)
                        
                        if text_parts:
                            transcript_parts.append(f"{role}: {' '.join(text_parts)}")
                
                self.transcript = "\n".join(transcript_parts)
                
            if report and hasattr(report, 'audio_recording_path') and report.audio_recording_path:
                self.recording_url = str(report.audio_recording_path.absolute())
                
        except Exception as e:
            logger.error(f"Error capturing session report: {e}")
        
        # Complete the call in database
        duration = self.calculate_duration()
        
        with VoiceAgentDB() as db:
            db.complete_call(
                correlation_id=self.voice_trigger.correlation_id,
                disposition=self.disposition,
                transcript=self.transcript,
                recording_url=self.recording_url,
                duration_seconds=duration,
                voicemail_left=self.voicemail_left,
                was_transferred=self.was_transferred,
                escalation_required=self.escalation_required,
                notes=f"Call ended. Transcript hash: {self.generate_transcript_hash(self.transcript)[:16]}..."
            )
            
            db.log_audit_event(
                event_type="AGENT_DISCONNECTED",
                correlation_id=self.voice_trigger.correlation_id,
                details={
                    "call_session_id": str(self.call_session_id),
                    "duration_seconds": duration,
                    "disposition": self.disposition.value if self.disposition else None
                }
            )
        
        # Generate outcome
        outcome = self.generate_voice_outcome()
        logger.info(f"Call completed: {outcome.to_json()}")
    
    def generate_voice_outcome(self) -> VoiceOutcome:
        """Generate the voice outcome event with transcript data"""
        return VoiceOutcome(
            event_type="VOICE_OUTCOME",
            correlation_id=self.voice_trigger.correlation_id,
            disposition=self.disposition.value if self.disposition else Disposition.CALL_FAILED.value,
            connected=self.connected,
            voicemail_left=self.voicemail_left,
            was_transferred=self.was_transferred,
            escalation_required=self.escalation_required,
            duration_seconds=self.calculate_duration(),
            transcript=self.transcript,
            transcript_hash=self.generate_transcript_hash(self.transcript),
            recording_url=self.recording_url,
            timestamp=datetime.now(timezone.utc)
        )


# ============== Agent Server Setup ==============

server = agents.AgentServer()


@server.rtc_session(agent_name="business-support-agent")
async def business_support_agent(ctx: agents.JobContext):
    """Main entrypoint for the business support voice agent"""
    
    # Check kill switch
    if check_kill_switch():
        logger.warning("Kill switch is ON - agent disabled")
        return
    
    logger.info("Business Support Voice Agent starting...")
    
    # Parse voice trigger from metadata
    try:
        voice_trigger = VoiceTrigger(**ctx.job.metadata)
        logger.info(f"Processing voice trigger: {voice_trigger.correlation_id}")
    except Exception as e:
        logger.error(f"Failed to parse voice trigger: {e}")
        return
    
    # Determine call direction from trigger
    phone_number = voice_trigger.contact.phone_e164
    sip_trunk_id = voice_trigger.sip_trunk_id
    direction = CallDirection.OUTBOUND if voice_trigger.is_outbound else CallDirection.INBOUND

    # Create call session in database
    call_session_id = None
    try:
        with VoiceAgentDB() as db:
            session = db.create_call_session(
                correlation_id=voice_trigger.correlation_id,
                direction=direction,
                phone_e164=phone_number,
                contact_name=voice_trigger.contact.name,
                sip_trunk_id=sip_trunk_id,
                call_window_start=voice_trigger.contact.call_window_start,
                call_window_end=voice_trigger.contact.call_window_end,
                timezone=voice_trigger.contact.timezone,
                max_attempts=voice_trigger.policy.max_attempts,
                attempt_number=voice_trigger.attempt_number,
                retry_interval_minutes=voice_trigger.policy.retry_interval_minutes,
                timebox_hours=voice_trigger.policy.timebox_hours,
                context=voice_trigger.context,
                room_name=ctx.room.name
            )
            call_session_id = session.id
            
            db.log_audit_event(
                event_type="AGENT_INITIATED",
                correlation_id=voice_trigger.correlation_id,
                call_session_id=call_session_id
            )
    except Exception as e:
        logger.error(f"Failed to create call session: {e}")
        return
    
    # Create agent instance (direction determined from voice_trigger)
    agent_handler = BusinessSupportAgent(
        voice_trigger=voice_trigger,
        call_session_id=call_session_id
    )
    
    # Place outbound call if configured
    if direction == CallDirection.OUTBOUND and sip_trunk_id:
        logger.info(f"Placing outbound call to {phone_number} using trunk {sip_trunk_id}")
        
        try:
            await ctx.connect(auto_subscribe=agents.AutoSubscribe.AUDIO_ONLY)
            
            # Create SIP participant (outbound call)
            await ctx.api.sip.create_sip_participant(
                api.CreateSIPParticipantRequest(
                    room_name=ctx.room.name,
                    sip_trunk_id=sip_trunk_id,
                    sip_call_to=phone_number,
                    participant_identity=phone_number,
                    wait_until_answered=True,
                    media_encryption=api.SIPMediaEncryption.SIP_MEDIA_ENCRYPT_ALLOW,
                )
            )
            
            agent_handler.connected = True
            logger.info("Call connected successfully")
            
        except api.TwirpError as e:
            logger.error(f"SIP call failed (TwirpError): {e.message}")
            
            with VoiceAgentDB() as db:
                db.update_call_status(
                    correlation_id=voice_trigger.correlation_id,
                    status=CallStatus.NO_ANSWER,
                    notes=f"SIP error: {e.message}"
                )
            return
            
        except Exception as e:
            logger.error(f"SIP call failed: {type(e).__name__}: {e}")
            
            with VoiceAgentDB() as db:
                db.update_call_status(
                    correlation_id=voice_trigger.correlation_id,
                    status=CallStatus.FAILED,
                    notes=str(e)
                )
            return
    else:
        # Inbound call - connect to room
        logger.info("Handling inbound call")
        await ctx.connect(auto_subscribe=agents.AutoSubscribe.AUDIO_ONLY)
        agent_handler.connected = True
    
    # Create agent session
    session = AgentSession(
        llm=openai.realtime.RealtimeModel(
            model='gpt-4o-realtime-preview-2024-12-17',
            modalities=["text", "audio"],
            voice="alloy",
            temperature=0.7,
            turn_detection=TurnDetection(
                type="server_vad",
                threshold=0.5,
                prefix_padding_ms=300,
                silence_duration_ms=500,
            )
        ),
    )
    
    # Event for call end
    call_ended = asyncio.Event()
    
    @ctx.room.on("disconnected")
    def on_disconnected():
        call_ended.set()
    
    # Start session
    await session.start(
        room=ctx.room,
        agent=agent_handler,
        room_options=room_io.RoomOptions(
            audio_input=room_io.AudioInputOptions(sample_rate=16000)
        )
    )
    
    # Wait for call to end
    await call_ended.wait()
    
    # Cleanup
    await agent_handler.on_exit()
    
    logger.info(f"Agent session completed for {call_session_id}")


if __name__ == "__main__":
    agents.cli.run_app(server)
