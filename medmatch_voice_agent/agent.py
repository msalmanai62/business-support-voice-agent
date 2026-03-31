"""
MedMatch Voice Agent
Core agent implementation using LiveKit Agents framework
"""
import asyncio
import hashlib
import json
import logging
import os
import aiohttp
from datetime import datetime, timezone
from typing import Optional
from dotenv import load_dotenv

load_dotenv('.env')

from livekit import api
from livekit.protocol.sip import SIPMediaEncryption
from livekit import agents
from livekit.agents import (
    AgentServer,
    AgentSession,
    Agent,
    room_io,
    RunContext
)
from livekit.plugins import openai
from livekit.agents.beta.tools import EndCallTool
from openai.types.beta.realtime.session import TurnDetection



from medmatch_voice_agent.models import (
    VoiceTrigger, 
    VoiceOutcome, 
    AuditInfo, 
    Disposition,
)
from livekit.agents import get_job_context
from medmatch_voice_agent.script_registry import get_script, is_script_allowed, GLOBAL_RULES

from medmatch_voice_agent.response_templates import get_disposition_explanation

logger = logging.getLogger(__name__)

async def send_voice_outcome_callback(outcome: VoiceOutcome) -> bool:
    """
    Send VOICE_OUTCOME back to the system for processing
    This calls back to our Lambda function which will:
    1. Update DynamoDB records
    2. Send webhook to Mladen's system
    3. Handle retry logic if needed
    """
    try:
        logger.info(f"Voice outcome: {outcome.to_json()}")
        
        # Get callback URL from environment variable
        callback_url = os.environ.get('VOICE_OUTCOME_CALLBACK_URL')
        if not callback_url:
            # Fallback: try to construct from environment
            lambda_function_name = os.environ.get('OUTCOME_PROCESSOR_FUNCTION_NAME', 'medmatch-voice-agent-dev-outcome-processor')
            aws_region = os.environ.get('AWS_REGION', 'us-east-1')
            callback_url = f"https://{lambda_function_name}.lambda-url.{aws_region}.on.aws/"
        
        logger.info(f"Sending VOICE_OUTCOME to callback URL: {callback_url}")
        
        # Prepare the payload
        payload = {
            "event_type": "VOICE_OUTCOME_CALLBACK",
            "outcome": json.loads(outcome.to_json())
        }
        
        headers = {
            'Content-Type': 'application/json',
            'User-Agent': 'MedMatch-Voice-Agent/1.0.0',
            'X-Correlation-ID': outcome.correlation_id
        }
        
        # Send async HTTP request with timeout and retries
        timeout = aiohttp.ClientTimeout(total=30)
        
        async with aiohttp.ClientSession(timeout=timeout) as session:
            for attempt in range(3):  # 3 retry attempts
                try:
                    logger.info(f"Sending VOICE_OUTCOME callback (attempt {attempt + 1}/3)")
                    
                    async with session.post(callback_url, json=payload, headers=headers) as response:
                        if response.status == 200:
                            logger.info(f"VOICE_OUTCOME callback successful: {outcome.correlation_id}")
                            return True
                        else:
                            response_text = await response.text()
                            logger.warning(f"Callback returned {response.status}: {response_text}")
                            
                except aiohttp.ClientError as e:
                    logger.warning(f"Callback request failed on attempt {attempt + 1}: {e}")
                except asyncio.TimeoutError:
                    logger.warning(f"Callback timeout on attempt {attempt + 1}")
                
                if attempt < 2:  # Don't sleep on last attempt
                    await asyncio.sleep(2 ** attempt)  # Exponential backoff: 1s, 2s
        
        logger.error(f"Failed to send VOICE_OUTCOME callback after 3 attempts: {outcome.correlation_id}")
        return False
        
    except Exception as e:
        logger.error(f"Unexpected error sending VOICE_OUTCOME callback: {e}")
        return False

async def hangup_call():
    """Hang up the call by deleting the room"""
    try:
        ctx = get_job_context()
        if ctx is not None:
            await ctx.api.room.delete_room(
                api.DeleteRoomRequest(room=ctx.room.name)
            )
    except Exception as e:
        logger.error(f"Error hanging up call: {e}")

class MedMatchAgent(Agent):
    """
    MedMatch Voice Agent for handling outbound medical calls
    """
    
    def __init__(self, voice_trigger: VoiceTrigger):
        self.voice_trigger = voice_trigger
        self.script_def = get_script(voice_trigger.script_id)
        self.context = voice_trigger.context
        self.disposition: Optional[Disposition] = None
        self.connected = False
        self.voicemail_left = False
        self.escalation_required = False
        self.transcript: str = ""
        self.recording_url: Optional[str] = None
        

        end_call_tool = EndCallTool(
            extra_description="Ends the call with a structured disposition code after the communication is finished. Use this to end the conversation AFTER confirming the final outcome with the user.",
            delete_room=True,
            # end_instructions="Thank the user for their time and wish them a good day.",
        )

        # System Instructions perfectly aligned with the PDF "Global Rules" and "Script Library"
        instructions = f"""
        You are the MedMatch Voice Agent, an automated AI assistant calling on behalf of {self.context.org_name}.
        You are speaking to a {self.voice_trigger.contact.entity_type} (Role: {self.context.office_role}).

        {GLOBAL_RULES}

        - SCRIPT TO FOLLOW: {self.script_def.name}
        - PURPOSE: {self.script_def.purpose}

        # OPENING (Read this exactly as written): 
        {self.script_def.format_opening(self.context)}

        # CONVERSATION FLOW AND DISPOSITIONS (Follow this exact tree to determine outcomes):
        {json.dumps(self.script_def.format_questions(self.context), indent=2)}

        # ALLOWED DISPOSITIONS FOR THIS SCRIPT:
        {[d.value for d in self.script_def.allowed_dispositions]}

        ESCALATION CRITERIA (Call the `escalate` tool if these occur):
        {self.script_def.escalation_criteria}

        # How to escalate the call:
        - When you detect escalation, call the escalate tool. The tool will guide you on how to end the call.

        # HOW TO END THE CALL (CRITICAL):
        - For regular dispositions: Use set_disposition(disposition) tool, then follow its instructions to say the exact response and use end call tool.
        - For escalations: Use escalate tool, then follow its instructions to say the exact response and use end call tool.
        - Always follow the tool's instructions for what to say before ending the call.
        - End the call immediately after saying the required message and do not wait for user response.
        """
        super().__init__(instructions=instructions, tools = end_call_tool.tools)

    async def on_enter(self) -> None:
        """Called when the agent is first activated."""
        logger.info("MedMatch activated")

        # Use the script-specific opening template instead of generic greeting
        opening_template = self.script_def.format_opening(self.context)
        opening_instructions = f"Read the following opening message exactly as written: '{opening_template}'"
        await self.session.generate_reply(instructions=opening_instructions)


    @agents.function_tool(description="Use this tool before ending the call to set the disposition after the conversation")
    async def set_disposition(
        self,
        disposition: str,
        notes: Optional[str] = None,
    ):
        """Set a specific disposition - simplified validation"""
        try:
            disp_enum = Disposition(disposition)
            if disp_enum not in self.script_def.allowed_dispositions:
                # If LLM guesses a wrong disposition, reject it so it tries again
                return f"Error: {disposition} not allowed for script. Allowed: {[d.value for d in self.script_def.allowed_dispositions]}"
            
            # Valid disposition - set it
            self.disposition = disp_enum
            logger.info(f"Setting disposition: {disposition}, notes: {notes}")

            # Get the explanation but don't force speech - let the LLM handle it
            disp_expl = get_disposition_explanation(disposition=disp_enum)
            
            return f"System: Disposition '{disposition}' recorded successfully. Say exactly: '{disp_expl}' then use the end call tool to end the call."
            
        except ValueError:
            return f"Error: Invalid disposition {disposition}"

    @agents.function_tool(description="Flags the call for human review. Use when PHI is requested, clinical questions asked, or conversation goes off-script.")
    async def escalate(self, reason: str):
        """Escalate call to human review (No SIP transfer, just backend task generation)"""
        self.escalation_required = True
        self.disposition = Disposition.ESCALATION_REQUIRED

        disp_expl = get_disposition_explanation(disposition=Disposition.ESCALATION_REQUIRED)
        
        logger.warning(f"Call escalated: {reason}. Disposition: {self.disposition}")

        return f"Call escalated with disposition {self.disposition}. Say exactly: '{disp_expl}' then use the end call tool to end the call."

    @agents.function_tool(description="Call this tool if you detect a voicemail system, AFTER hearing the voicemail greeting beep.")
    async def detected_voicemail(self, ctx: RunContext):
        """Handle voicemail detection and leave message - actually speaks the voicemail"""
        self.voicemail_left = True
        logger.info("Voicemail detected - leaving message")
        
        # Get the voicemail template to read
        voicemail_template = self.script_def.format_voicemail(self.context)
        
        # Actually speak the voicemail message (this is the fix!)
        voicemail_instructions = f"Read the following voicemail message exactly as written, then pause for 2 seconds, then say 'Thank you' and hang up: '{voicemail_template}'"
        await self.session.generate_reply(instructions=voicemail_instructions)
        
        # Set disposition and return guidance
        self.disposition = Disposition.VOICEMAIL_LEFT
        
        return f"Voicemail message has been left. Disposition is now set to VOICEMAIL_LEFT. Please use the end call tool to hang up now."
        
    def generate_transcript_hash(self, transcript: str) -> str:
        """Generate SHA-256 hash of transcript for audit"""
        print("============== Transcript ==================\n", transcript)
        return hashlib.sha256(transcript.encode('utf-8')).hexdigest()

    async def generate_voice_outcome(self) -> VoiceOutcome:
        """Generate the voice outcome event with transcript data"""
        return VoiceOutcome(
            event_type="VOICE_OUTCOME",
            correlation_id=self.voice_trigger.correlation_id,
            referral_id=self.voice_trigger.referral_id,
            script_id=self.voice_trigger.script_id,
            attempt_number=self.voice_trigger.attempt_number,
            disposition=self.disposition or Disposition.CALL_FAILED,
            connected=self.connected,
            voicemail_left=self.voicemail_left,
            escalation_required=self.escalation_required,
            timestamp=datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
            audit=AuditInfo(
                agent_version="voice-agent-1.0.0",
                transcript_hash=self.generate_transcript_hash(self.transcript),
                recording_enabled=bool(self.recording_url)
            )
        )

# Create the agent server
server = AgentServer()

async def on_session_end(ctx: agents.JobContext, agent_handler: MedMatchAgent) -> None:
    """Callback to capture session report with transcript and recording data"""
    try:
        logger.info("Session ending - capturing transcript and recording data")
        
        # Get the session report which includes transcript and recording metadata
        report = ctx.make_session_report()
        
        # Extract transcript from chat_history (ChatContext object)
        transcript_parts = []
        if report and hasattr(report, 'chat_history'):
            # chat_history is a ChatContext object with items property
            for item in report.chat_history.items:
                # Each item is a ChatMessage with role and content (list of ChatContent)
                role = item.role if hasattr(item, 'role') else 'unknown'
                
                # content is a list of ChatContent objects (strings or other content types)
                if hasattr(item, 'content') and item.content:
                    # Extract text from content list
                    text_parts = []
                    for content_item in item.content:
                        if isinstance(content_item, str):
                            text_parts.append(content_item)
                        elif hasattr(content_item, 'text'):
                            text_parts.append(content_item.text)
                    
                    if text_parts:
                        transcript_parts.append(f"{role}: {' '.join(text_parts)}")
        
        # Store the full transcript
        agent_handler.transcript = "\n".join(transcript_parts) if transcript_parts else ""
        
        # Extract recording path if available
        if report and hasattr(report, 'audio_recording_path') and report.audio_recording_path:
            # audio_recording_path is a Path object
            agent_handler.recording_url = str(report.audio_recording_path.absolute())
        
        logger.info(f"Transcript captured: {len(agent_handler.transcript)} chars, Recording path: {agent_handler.recording_url}")
        
    except Exception as e:
        logger.error(f"Error capturing session report: {e}", exc_info=True)

@server.rtc_session(agent_name="medmatch-voice-agent")
async def medmatch_agent(ctx: agents.JobContext):
    """Main entrypoint for the MedMatch voice agent"""
    logger.info("MedMatch Voice Agent starting...")
    
    # Store agent_handler reference for session end callback
    agent_handler = None
    
    try:
        voice_trigger = VoiceTrigger.from_json(ctx.job.metadata)
        logger.info(f"Processing voice trigger for script: {voice_trigger.script_id}")
    except Exception as e:
        logger.warning(f"Failed to parse voice trigger. It may be console mode")
        with open('example_voice_trigger.json', 'r') as f:
            voice_trigger_data = json.load(f)
            voice_trigger = VoiceTrigger.from_json(json.dumps(voice_trigger_data))
    
    if not is_script_allowed(voice_trigger.script_id):
        logger.error(f"Script {voice_trigger.script_id} not in approved registry")
        return
    
    agent_handler = MedMatchAgent(voice_trigger)

    phone_number = voice_trigger.contact.phone_e164
    sip_trunk_id = voice_trigger.sip_trunk_id

    
    if phone_number and sip_trunk_id:
        logger.info(f"Placing outbound call to {phone_number} using trunk {sip_trunk_id}")
        try:
            # Connect to the room
            await ctx.connect(auto_subscribe=agents.AutoSubscribe.AUDIO_ONLY)
            await ctx.api.sip.create_sip_participant(
                api.CreateSIPParticipantRequest(
                    room_name=ctx.room.name,
                    sip_trunk_id=sip_trunk_id,
                    sip_call_to=phone_number,
                    participant_identity=phone_number,
                    wait_until_answered=True,
                    media_encryption=SIPMediaEncryption.SIP_MEDIA_ENCRYPT_ALLOW,
                )
            )
            agent_handler.connected = True
            logger.info("Call connected successfully")
        except api.TwirpError as e:
            logger.error(f"SIP call failed (TwirpError): {e.message}")
            agent_handler.disposition = Disposition.NO_ANSWER
            outcome = await agent_handler.generate_voice_outcome()
            await send_voice_outcome_callback(outcome)
            logger.info("Failed call outcome sent - shutting down")
            return
        except Exception as e:
            # Catch all other exceptions (network errors, declined calls, etc.)
            error_type = type(e).__name__
            logger.error(f"SIP call failed ({error_type}): {str(e)}")
            
            # Determine disposition based on error type
            if "ServerDisconnectedError" in error_type or "declined" in str(e).lower() or "busy" in str(e).lower():
                agent_handler.disposition = Disposition.NO_ANSWER
                logger.info("Call was declined, busy, or not answered")
            else:
                agent_handler.disposition = Disposition.CALL_FAILED
                logger.info("Call failed for unknown reason")
            
            outcome = await agent_handler.generate_voice_outcome()
            await send_voice_outcome_callback(outcome)
            logger.info("Failed call outcome sent - shutting down")
            return
    elif phone_number and not sip_trunk_id:
        logger.warning(f"Phone number provided ({phone_number}) but no SIP trunk ID - skipping outbound call")
    elif not phone_number:
        logger.info("No phone number provided - agent will handle inbound calls only")

    session = AgentSession(
        llm=openai.realtime.RealtimeModel(
            model='gpt-4o-realtime-preview-2024-12-17',
            modalities=["text", "audio"],
            voice="alloy",
            temperature=0.7,
            turn_detection=TurnDetection(
                type="server_vad",
                threshold=0.5,
                prefix_padding_ms=300,  # Reduced from 400ms for faster response
                silence_duration_ms=500,  # Reduced from 700ms for faster turn detection
            )
        ),
    )

    # Create an event to signal when the call ends
    call_ended = asyncio.Event()
    
    # Listen for room disconnection to know when call ends
    @ctx.room.on("disconnected")
    def on_disconnected():
        call_ended.set()
    
    # Start the session
    await session.start(
        room=ctx.room,
        agent=agent_handler,
        room_options=room_io.RoomOptions(
            audio_input=room_io.AudioInputOptions(sample_rate=16000)
        )
    )
        
    # Wait for the call to end (room disconnection)
    # The agent will interact automatically via the session
    # The call ends when: 1) end_call tool is used, 2) SIP participant disconnects, or 3) room is deleted
    await call_ended.wait()
    
    # Capture session data before generating outcome (only once, after call ends)
    await on_session_end(ctx, agent_handler)
    
    # Generate final outcome after call completes (now with transcript data)
    outcome = await agent_handler.generate_voice_outcome()

    # Send VOICE_OUTCOME back to the system
    await send_voice_outcome_callback(outcome)

if __name__ == "__main__":
    agents.cli.run_app(server)
