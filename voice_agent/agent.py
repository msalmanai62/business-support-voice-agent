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
from typing import Optional
from uuid import UUID

from dotenv import load_dotenv
from livekit import api, agents, rtc
from livekit.agents import (
    AgentSession,
    Agent,
    RunContext,
    JobProcess,
    inference,
    TurnHandlingOptions,
)
from livekit.plugins import silero
from livekit.agents.beta.tools import EndCallTool
from livekit.plugins.turn_detector.english import EnglishModel

from voice_agent.models import VoiceTrigger, VoiceOutcome, CallDirection, CallStatus, Disposition
from voice_agent.db_operations import VoiceAgentDB
from voice_agent.utils.redis_client import check_kill_switch

logger = logging.getLogger(__name__)

load_dotenv(override=True)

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
- If you detect voicemail (beep tone), call detected_voicemail immediately
- Keep voicemail under 30 seconds

HOW TO END THE CALL (CRITICAL):
- For normal endings: Use set_disposition(disposition) tool first, follow its exact instructions, then use end_call.
- For voicemail: Use detected_voicemail tool — it handles the message and guides you to end.
- For transfers: Use transfer_call tool — it handles the full transfer flow.
- For DNC requests: Use add_to_dnc first, then set_disposition with 'decline', then end_call.
- ALWAYS call set_disposition BEFORE end_call so the outcome is recorded.
- End the call immediately after saying the required closing message — do not wait for a reply.
"""


class BusinessSupportAgent(Agent):
    """
    General business support agent with RAG and transfer capabilities.
    """

    def __init__(
        self,
        voice_trigger: VoiceTrigger,
        call_session_id: UUID,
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

        end_call_tool = EndCallTool(
            extra_description=(
                "Ends the call professionally. Use ONLY after set_disposition has been called "
                "and you have said the required closing message to the customer."
            ),
            delete_room=True,
        )

        instructions = self._build_instructions()
        super().__init__(instructions=instructions, tools=end_call_tool.tools)

    # ------------------------------------------------------------------
    # Instructions
    # ------------------------------------------------------------------

    def _build_instructions(self) -> str:
        context = self.voice_trigger.context
        return SYSTEM_INSTRUCTIONS + f"""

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
1. rag_query          - Query the knowledge base to answer customer questions
2. transfer_call      - Transfer the call to a human representative
3. detected_voicemail - Handle voicemail after hearing the beep
4. set_disposition    - Record the outcome of the call (REQUIRED before end_call)
5. add_to_dnc         - Add number to Do Not Call list when customer requests it
6. end_call           - End the call (use ONLY after set_disposition)

TRANSFER NUMBER: {TRANSFER_NUMBER or 'Not configured'}
"""

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def on_enter(self) -> None:
        """Called when the agent is activated."""
        logger.info(f"Business Support Agent activated for {self.call_session_id}")
        self.call_start_time = datetime.now(timezone.utc)

        with VoiceAgentDB() as db:
            db.update_call_status(
                correlation_id=self.voice_trigger.correlation_id,
                status=CallStatus.CONNECTED,
            )
            db.log_audit_event(
                event_type="AGENT_CONNECTED",
                correlation_id=self.voice_trigger.correlation_id,
                call_session_id=self.call_session_id,
                details={
                    "direction": self.direction.value,
                    "agent_version": AGENT_VERSION,
                },
            )

        if self.direction == CallDirection.OUTBOUND:
            org_name = self.voice_trigger.context.get("org_name", "our company")
            greeting = (
                f"Hello! This is an automated call from {org_name}. "
                "I'm your business support assistant. How can I help you today?"
            )
        else:
            greeting = (
                "Hello! Thank you for calling. "
                "I'm your automated business support assistant. How can I help you today?"
            )

        await self.session.generate_reply(instructions=greeting)

    # ------------------------------------------------------------------
    # Tools
    # ------------------------------------------------------------------

    @agents.function_tool(
        description=(
            "Query the knowledge base to find information for customer questions. "
            "Use this when you need to look up facts, policies, or procedures."
        )
    )
    async def rag_query(
        self,
        query: str,
        k: int = 3,
        source_tag: Optional[str] = None,
    ) -> str:
        """
        Args:
            query: The specific question or topic to search for.
            k: Number of results to retrieve (1-5).
            source_tag: Optional filter by document type (e.g. 'support_docs', 'faq').
        """
        logger.info(f"RAG query from call {self.call_session_id}: {query}")

        # Speak an acknowledgment so the caller isn't met with silence during the async lookup.
        await self.session.generate_reply(
            instructions="Say exactly one short sentence: 'Let me look that up for you.' — then stop speaking."
        )

        from voice_agent.tools.rag_query import rag_query_tool
        result = await rag_query_tool(
            query=query,
            tenant_id=self.tenant_id,
            call_session_id=str(self.call_session_id),
            k=k,
            source_tag=source_tag,
        )
        return result

    @agents.function_tool(
        description=(
            "Transfer the call to a human representative. "
            "Use when the customer asks for a human, for complex issues, or when escalation is needed."
        )
    )
    async def transfer_call(
        self,
        ctx: RunContext,
        reason: str,
        transfer_message: str = "Please hold while I transfer you to a representative who can better assist you.",
    ) -> str:
        """
        Args:
            reason: Why the transfer is needed (for logging).
            transfer_message: Message to speak before transferring.
        """
        if not TRANSFER_NUMBER:
            return (
                "Transfer is not currently available. "
                "Let me take a message and have someone call you back."
            )

        logger.info(f"Transferring call {self.call_session_id}: {reason}")

        from livekit.agents import get_job_context
        job_ctx = get_job_context()

        if not job_ctx:
            return "I'm unable to transfer at this moment. Let me take a message for you."

        # Per LiveKit docs: find the SIP caller by ParticipantKind — identity is set at dispatch
        # time and may differ from the phone number.
        sip_participant = next(
            (
                p for p in job_ctx.room.remote_participants.values()
                if p.kind == rtc.ParticipantKind.PARTICIPANT_KIND_SIP
            ),
            None,
        )

        if sip_participant is None:
            logger.warning("No active SIP participant found in room — cannot transfer")
            return "I'm unable to locate the active caller to transfer. Let me take a message for you."

        # Speak transfer message and let it finish before the SIP REFER fires.
        await ctx.session.generate_reply(instructions=transfer_message)

        with VoiceAgentDB() as db:
            db.log_audit_event(
                event_type="CALL_TRANSFER_INITIATED",
                correlation_id=self.voice_trigger.correlation_id,
                call_session_id=self.call_session_id,
                details={
                    "reason": reason,
                    "transfer_to": TRANSFER_NUMBER,
                    "sip_participant_identity": sip_participant.identity,
                },
            )

        try:
            # Per LiveKit docs: pass the room-assigned identity (not the phone number)
            # and use tel: prefix on the destination.
            await job_ctx.api.sip.transfer_sip_participant(
                api.TransferSIPParticipantRequest(
                    room_name=job_ctx.room.name,
                    participant_identity=sip_participant.identity,
                    transfer_to=f"tel:{TRANSFER_NUMBER}",
                    play_dialtone=False,
                )
            )

            self.was_transferred = True
            self.disposition = Disposition.TRANSFERRED_TO_HUMAN
            logger.info(f"SIP transfer successful for call {self.call_session_id}")
            return "Transfer successful. The caller has been connected to a human representative."

        except Exception as e:
            logger.error(f"SIP transfer failed for call {self.call_session_id}: {e}")
            return (
                "I'm having trouble connecting you to a representative. "
                "Let me take your information and have someone call you back. "
                "Please provide your name and the best number to reach you."
            )

    @agents.function_tool(
        description=(
            "Set the call disposition before ending. "
            "REQUIRED — always call this before using end_call to record the outcome."
        )
    )
    async def set_disposition(
        self,
        disposition: str,
        notes: Optional[str] = None,
    ) -> str:
        """
        Args:
            disposition: Outcome of the call. Valid values: resolved, transferred_to_human,
                         escalation_required, callback_scheduled, information_provided,
                         voicemail_left, no_answer, call_failed, wrong_number, decline, no_response.
            notes: Optional additional notes.
        """
        try:
            disp_enum = Disposition(disposition)
        except ValueError:
            valid = [d.value for d in Disposition]
            return f"Invalid disposition '{disposition}'. Valid options are: {valid}"

        self.disposition = disp_enum
        logger.info(f"Disposition set for {self.call_session_id}: {disposition}, notes: {notes}")

        closing_lines = {
            Disposition.RESOLVED: "Thank you for calling. Your issue has been resolved. Have a great day!",
            Disposition.INFORMATION_PROVIDED: "Thank you for calling. I hope that information was helpful. Have a great day!",
            Disposition.CALLBACK_SCHEDULED: "Thank you. We've scheduled a callback for you. Have a great day!",
            Disposition.TRANSFERRED_TO_HUMAN: "Connecting you now. Have a great day!",
            Disposition.ESCALATION_REQUIRED: "We've flagged your case for priority review. Someone will follow up shortly. Thank you.",
            Disposition.VOICEMAIL_LEFT: "Thank you. Goodbye.",
            Disposition.WRONG_NUMBER: "I apologize for the confusion. Goodbye.",
            Disposition.DECLINE: "I understand. Thank you for your time. Goodbye.",
            Disposition.NO_RESPONSE: "We weren't able to connect today. Goodbye.",
        }
        closing = closing_lines.get(disp_enum, "Thank you for calling. Have a great day!")

        return (
            f"Disposition '{disposition}' recorded successfully. "
            f"Say exactly: '{closing}' then use the end_call tool to end the call."
        )

    @agents.function_tool(
        description="Handle voicemail detection. Call this AFTER you hear the voicemail greeting beep."
    )
    async def detected_voicemail(self) -> str:
        """Leave a voicemail message and guide the LLM to end the call."""
        self.voicemail_left = True
        self.disposition = Disposition.VOICEMAIL_LEFT

        org_name = self.voice_trigger.context.get("org_name", "our company")
        callback = self.voice_trigger.context.get("callback_number", "")

        voicemail_message = (
            f"Hello, this is an automated call from {org_name}. "
            "We were trying to reach you regarding a business matter. "
            f"Please call us back at {callback} during business hours. Thank you!"
        )

        await self.session.generate_reply(
            instructions=f"Read exactly: '{voicemail_message}'"
        )

        logger.info(f"Voicemail left for call {self.call_session_id}")
        return "Voicemail message has been left. Disposition set to VOICEMAIL_LEFT. Use the end_call tool to hang up now."

    @agents.function_tool(
        description="Add the caller's phone number to the Do Not Call list when the customer requests not to be called again."
    )
    async def add_to_dnc(self, reason: str = "Customer request") -> str:
        """Add the current phone number to the DNC list."""
        with VoiceAgentDB() as db:
            db.add_to_dnc_list(
                phone_e164=self.voice_trigger.contact.phone_e164,
                reason=reason,
                source="customer_request",
            )
            db.log_audit_event(
                event_type="DNC_ADDED",
                correlation_id=self.voice_trigger.correlation_id,
                call_session_id=self.call_session_id,
                details={"reason": reason},
            )

        logger.info(f"Added {self.voice_trigger.contact.phone_e164} to DNC list")
        return (
            "I've noted that you do not wish to receive calls. "
            "You have been added to our Do Not Call list. "
            "Now please use set_disposition with 'decline' and then end the call."
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def generate_transcript_hash(self, transcript: str) -> str:
        return hashlib.sha256(transcript.encode("utf-8")).hexdigest()

    def calculate_duration(self) -> Optional[int]:
        if self.call_start_time:
            return int((datetime.now(timezone.utc) - self.call_start_time).total_seconds())
        return None

    def generate_voice_outcome(self) -> VoiceOutcome:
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
            timestamp=datetime.now(timezone.utc),
        )


# ============================================================
# Agent Server Setup
# ============================================================

server = agents.AgentServer()


def prewarm(proc: JobProcess):
    """Prewarm VAD model for faster first response."""
    vad = silero.VAD.load(
        min_speech_duration=0.05,
        min_silence_duration=0.2,
    )
    proc.userdata["vad"] = vad


server.setup_fnc = prewarm


async def on_session_end(ctx: agents.JobContext, agent_handler: BusinessSupportAgent) -> None:
    """Capture transcript and recording path from the session report after the call ends."""
    try:
        logger.info("Session ending - capturing transcript and recording data")

        report = ctx.make_session_report()

        transcript_parts = []
        if report and hasattr(report, "chat_history"):
            for item in report.chat_history.items:
                role = item.role if hasattr(item, "role") else "unknown"
                if hasattr(item, "content") and item.content:
                    text_parts = []
                    for content_item in item.content:
                        if isinstance(content_item, str):
                            text_parts.append(content_item)
                        elif hasattr(content_item, "text"):
                            text_parts.append(content_item.text)
                    if text_parts:
                        transcript_parts.append(f"{role}: {' '.join(text_parts)}")

        agent_handler.transcript = "\n".join(transcript_parts) if transcript_parts else ""

        if report and hasattr(report, "audio_recording_path") and report.audio_recording_path:
            agent_handler.recording_url = str(report.audio_recording_path.absolute())

        logger.info(
            f"Transcript captured: {len(agent_handler.transcript)} chars, "
            f"Recording path: {agent_handler.recording_url}"
        )

    except Exception as e:
        logger.error(f"Error capturing session report: {e}", exc_info=True)


@server.rtc_session(agent_name="business-support-agent")
async def business_support_agent(ctx: agents.JobContext):
    """Main entrypoint for the Business Support voice agent."""
    logger.info("Business Support Voice Agent starting...")

    agent_handler: Optional[BusinessSupportAgent] = None

    # Kill-switch check
    if check_kill_switch():
        logger.warning("Kill switch is ON - agent disabled")
        return

    # ------------------------------------------------------------------
    # Parse voice trigger
    # ------------------------------------------------------------------
    try:
        metadata = ctx.job.metadata
        if isinstance(metadata, str):
            metadata = json.loads(metadata) if metadata.strip() else {}
        if not metadata:
            from voice_agent.models import ContactInfo, CallPolicy
            metadata = {
                "contact": ContactInfo(phone_e164="+1234567890", name="Test User").model_dump(),
                "policy": CallPolicy().model_dump(),
                "context": {"test": True},
            }
        voice_trigger = VoiceTrigger(**metadata)
        logger.info(f"Processing voice trigger: {voice_trigger.correlation_id}")
    except Exception as e:
        logger.warning(f"Failed to parse voice trigger: {e}. Falling back to console defaults.")
        from voice_agent.models import ContactInfo, CallPolicy
        voice_trigger = VoiceTrigger(
            contact=ContactInfo(phone_e164="+1234567890", name="Test User"),
            policy=CallPolicy(),
            context={"test": True},
        )

    direction = CallDirection.OUTBOUND if voice_trigger.is_outbound else CallDirection.INBOUND
    phone_number = voice_trigger.contact.phone_e164 if voice_trigger.contact else None
    sip_trunk_id = voice_trigger.sip_trunk_id

    # ------------------------------------------------------------------
    # DNC check (outbound only)
    # ------------------------------------------------------------------
    if direction == CallDirection.OUTBOUND and phone_number:
        try:
            with VoiceAgentDB() as db:
                if db.is_phone_on_dnc_list(phone_number):
                    logger.warning(f"Phone {phone_number} is on DNC list - blocking call")
                    return
        except Exception as e:
            logger.error(f"Error checking DNC list: {e}")

    # ------------------------------------------------------------------
    # Create or update call session in DB
    # ------------------------------------------------------------------
    call_session_id = None
    try:
        with VoiceAgentDB() as db:
            existing = db.get_call_by_correlation_id(voice_trigger.correlation_id)

            if existing:
                call_session_id = existing.id
                db.update_call_status(
                    correlation_id=voice_trigger.correlation_id,
                    status=CallStatus.INITIATED,
                    notes=f"Agent started, Room: {ctx.room.name}",
                )
                logger.info(f"Using existing call session: {call_session_id}")
            else:
                session_record = db.create_call_session(
                    correlation_id=voice_trigger.correlation_id,
                    direction=direction,
                    phone_e164=phone_number,
                    contact_name=voice_trigger.contact.name if voice_trigger.contact else None,
                    sip_trunk_id=sip_trunk_id,
                    context=voice_trigger.context,
                    room_name=ctx.room.name,
                )
                call_session_id = session_record.id
                logger.info(f"Created new call session: {call_session_id}")

            db.log_audit_event(
                event_type="AGENT_INITIATED",
                correlation_id=voice_trigger.correlation_id,
                call_session_id=call_session_id,
                details={"direction": direction.value, "room_name": ctx.room.name},
            )
    except Exception as e:
        logger.error(f"Failed to create/update call session: {e}")
        return

    # ------------------------------------------------------------------
    # Create agent instance
    # ------------------------------------------------------------------
    agent_handler = BusinessSupportAgent(
        voice_trigger=voice_trigger,
        call_session_id=call_session_id,
    )

    # ------------------------------------------------------------------
    # Place outbound SIP call (or connect for inbound)
    # ------------------------------------------------------------------
    if direction == CallDirection.OUTBOUND and sip_trunk_id:
        logger.info(f"Placing outbound call to {phone_number} using trunk {sip_trunk_id}")
        try:
            await ctx.connect(auto_subscribe=agents.AutoSubscribe.AUDIO_ONLY)

            await ctx.api.sip.create_sip_participant(
                api.CreateSIPParticipantRequest(
                    room_name=ctx.room.name,
                    sip_trunk_id=sip_trunk_id,
                    sip_call_to=phone_number,
                    participant_identity=phone_number,
                    wait_until_answered=True,
                )
            )
            agent_handler.connected = True
            logger.info("Call connected successfully")

        except api.TwirpError as e:
            logger.error(f"SIP call failed (TwirpError): {e.message}")
            agent_handler.disposition = Disposition.NO_ANSWER
            await complete_call_session(ctx, agent_handler)
            return

        except Exception as e:
            error_type = type(e).__name__
            logger.error(f"SIP call failed ({error_type}): {str(e)}")
            if (
                "declined" in str(e).lower()
                or "busy" in str(e).lower()
                or "486" in str(e)
            ):
                agent_handler.disposition = Disposition.NO_ANSWER
            else:
                agent_handler.disposition = Disposition.CALL_FAILED
            await complete_call_session(ctx, agent_handler)
            return

    else:
        # Inbound, or outbound without a SIP trunk (dev/console mode)
        await ctx.connect(auto_subscribe=agents.AutoSubscribe.AUDIO_ONLY)
        if direction == CallDirection.OUTBOUND and not sip_trunk_id:
            logger.warning(
                f"Phone number provided ({phone_number}) but no SIP trunk ID - skipping outbound dial"
            )

    # ------------------------------------------------------------------
    # Build AgentSession (STT → LLM → TTS pipeline)
    # ------------------------------------------------------------------
    session = AgentSession(
        stt=inference.STT(model="deepgram/nova-3", language="multi"),
        llm=inference.LLM(model="openai/gpt-5.2-chat-latest"),
        tts=inference.TTS(
            model="cartesia/sonic-3",
            voice="9626c31c-bec5-4cca-baa8-f8ba9e84c8bc",
        ),
        vad=silero.VAD.load(),
        turn_handling=TurnHandlingOptions(
            turn_detection=EnglishModel(),
        ),
    )

    # ------------------------------------------------------------------
    # Wait for call to end, then capture outcome.
    #
    # Two signals can indicate the call is over:
    #   1. ctx.room "disconnected" — fires when the room is deleted (EndCallTool
    #      with delete_room=True) or the SIP participant hangs up naturally.
    #   2. session "close"         — fires when the AgentSession itself closes.
    #      In practice the session closes ~7s before room deletion propagates,
    #      so waiting only on "disconnected" caused the 15s force-kill timeout
    #      and the DB writes never executed.
    #
    # asyncio.wait(FIRST_COMPLETED) unblocks on whichever arrives first.
    # try/finally guarantees cleanup runs even on CancelledError (force-kill).
    # ------------------------------------------------------------------
    room_disconnected = asyncio.Event()
    session_closed = asyncio.Event()

    @ctx.room.on("disconnected")
    def on_room_disconnected():
        logger.info("Room disconnected event fired")
        room_disconnected.set()

    await session.start(
        room=ctx.room,
        agent=agent_handler,
    )

    # Register session close listener after session.start() so the object exists
    session.on("close", lambda *_: session_closed.set())

    try:
        await asyncio.wait(
            [
                asyncio.ensure_future(room_disconnected.wait()),
                asyncio.ensure_future(session_closed.wait()),
            ],
            return_when=asyncio.FIRST_COMPLETED,
        )
        logger.info(
            f"Call end detected — "
            f"room_disconnected={room_disconnected.is_set()}, "
            f"session_closed={session_closed.is_set()}"
        )
    except asyncio.CancelledError:
        # LiveKit worker force-killed the process; still run cleanup
        logger.warning("Entrypoint task cancelled — running cleanup before exit")
    finally:
        # Capture transcript/recording FIRST, then write to DB
        await on_session_end(ctx, agent_handler)
        await complete_call_session(ctx, agent_handler)


async def complete_call_session(
    ctx: agents.JobContext, agent_handler: BusinessSupportAgent
) -> None:
    """
    Persist the final call outcome to the database.
    Called from the finally block (normal endings) or directly for pre-session
    SIP failures where no transcript exists yet.
    """
    try:
        if not agent_handler.call_session_id:
            logger.warning("No call session ID, skipping completion")
            return

        # Default disposition: if the call connected and we have a real conversation,
        # treat it as resolved; otherwise mark as failed.
        if not agent_handler.disposition:
            if agent_handler.connected and agent_handler.transcript and len(agent_handler.transcript) > 50:
                agent_handler.disposition = Disposition.RESOLVED
            else:
                agent_handler.disposition = Disposition.CALL_FAILED

        final_status = (
            CallStatus.FAILED
            if agent_handler.disposition in (Disposition.NO_ANSWER, Disposition.CALL_FAILED)
            else CallStatus.COMPLETED
        )

        outcome = agent_handler.generate_voice_outcome()

        with VoiceAgentDB() as db:
            db.complete_call(
                correlation_id=agent_handler.voice_trigger.correlation_id,
                disposition=agent_handler.disposition,
                transcript=agent_handler.transcript,
                recording_url=agent_handler.recording_url,
                duration_seconds=agent_handler.calculate_duration(),
                voicemail_left=agent_handler.voicemail_left,
                was_transferred=agent_handler.was_transferred,
                escalation_required=agent_handler.escalation_required,
                notes=f"Call ended. Outcome: {agent_handler.disposition.value}",
            )

            db.log_audit_event(
                event_type="CALL_COMPLETED",
                correlation_id=agent_handler.voice_trigger.correlation_id,
                call_session_id=agent_handler.call_session_id,
                details={
                    "disposition": agent_handler.disposition.value,
                    "final_status": final_status.value,
                    "duration_seconds": agent_handler.calculate_duration(),
                    "connected": agent_handler.connected,
                    "transcript_length": len(agent_handler.transcript) if agent_handler.transcript else 0,
                },
            )

        logger.info(f"Call completed and persisted: {outcome.model_dump()}")

    except Exception as e:
        logger.error(f"Error completing call session: {e}", exc_info=True)


if __name__ == "__main__":
    agents.cli.run_app(server)