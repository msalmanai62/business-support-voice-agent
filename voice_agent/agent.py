"""
Business Support Voice Agent
General AI assistant for handling business support calls with RAG and transfer capabilities.

Supports both telephony (inbound/outbound SIP) and web/browser (WebRTC) sessions
through the same entrypoint. The call channel (phone vs. web) is detected at
runtime from the LiveKit room's participant kind rather than trusted from
dispatch metadata, since metadata can be missing or wrong.

============================================================================
CHANGELOG (fix pass) -- see inline "FIX:" comments for details at each site
============================================================================
1. No more silent, unconnected exits. `check_kill_switch()` is now wrapped
   in try/except (a Redis blip must not kill the whole job), and a metadata
   parse failure in production now connects to the room and speaks a short
   apology instead of leaving the caller in dead air.
2. Audit logging (`_log_event`) is now fire-and-forget with a bounded
   timeout, tracked in a task set and drained before the job exits, so a
   slow/contended DB can no longer stall a live turn.
3. Removed the unused Silero VAD prewarm -- the Amazon Nova Sonic realtime model
   does its own built-in VAD/turn-detection, so this was pure CPU/RAM
   overhead on every warm process for zero benefit (see docs: realtime
   models overview -> "Turn detection and VAD").
4. Removed the hardcoded `instructions="You are a helpful assistant"` on
   RealtimeModel -- it was silently conflicting with the real
   SYSTEM_INSTRUCTIONS built by the Agent.
5. Fixed the "searches first, then says let me search" ordering bug.
   Manually calling generate_reply() from inside a function_tool races
   against the realtime model's own in-flight turn and is not a reliable
   scripting mechanism for speech-to-speech models. The acknowledgment is
   now part of the model's own instructed behavior (Option 1 from the
   review), so it happens *before* the model decides to call the tool, in
   the same turn, with no manual injection.
6. `add_to_dnc`'s DB write is now timeout-bounded so a stuck DB can't hang
   a live call indefinitely; it fails loudly to the caller instead of
   hanging silently.

NOT fixable in this file (deployment-level, see chat writeup):
- "Only one call at a time" is almost certainly a LiveKit Cloud agent
  deployment scaling/CPU-allocation setting, not an entrypoint bug.
- Whether kill-switch-on should also speak a fallback message (vs. staying
  silent by design) is a policy decision -- left as an explicit TODO below.
"""

# ============================================================
# Monkeypatch aiohttp.ClientSession to remove 'proxy' parameter
# from __init__ because livekit-agents passes it but standard
# aiohttp does not accept it in the constructor.
#
# TODO(tech-debt): this is a version-fragile hack tied to a specific
# livekit-agents/aiohttp pairing. Track the upstream fix and remove once
# livekit-agents stops passing `proxy` (or aiohttp accepts it again).
# ============================================================
import aiohttp
_original_client_session_init = aiohttp.ClientSession.__init__

def _patched_client_session_init(self, *args, **kwargs):
    kwargs.pop("proxy", None)
    return _original_client_session_init(self, *args, **kwargs)

aiohttp.ClientSession.__init__ = _patched_client_session_init
# ============================================================

import asyncio
import hashlib
import json
import logging
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID
from livekit import api, agents, rtc
from livekit.agents import (
    AgentSession,
    Agent,
    RunContext,
    JobProcess,
    RoomInputOptions,
)
from livekit.plugins import aws
from livekit.agents.beta.tools import EndCallTool

from models import (
    VoiceTrigger, VoiceOutcome, CallDirection, CallStatus, CallChannel, ContactInfo,
)
from db_operations import CallSessionRepo, DNCRepo, AuditLogRepo
from database import get_async_db_session
from redis_client import check_kill_switch
from transfer import detect_call_channel, transfer_to_human, find_sip_participant
from phone_utils import format_phone_number, is_web_call
import consultation_tools
from settings import get_settings

logger = logging.getLogger(__name__)

# ============================================================
# Agent configuration
# ============================================================
settings = get_settings()
AGENT_NAME = "business-support-agent-v3"
AGENT_VERSION = "business-support-agent-3.1.0"
LIVEKIT_URL = settings.LIVEKIT_URL
LIVEKIT_API_KEY = settings.LIVEKIT_API_KEY
LIVEKIT_API_SECRET = settings.LIVEKIT_API_SECRET
TRANSFER_NUMBER = settings.TRANSFER_PHONE_NUMBER

# How long to wait for an outbound call to be answered before giving up and
# marking it NO_ANSWER. `wait_until_answered=True` on the SIP participant
# create call blocks on the LiveKit SIP service's own semantics, but we still
# want a client-side safety net in case the far end / provider never resolves.
OUTBOUND_RING_TIMEOUT_SECONDS = settings.OUTBOUND_RING_TIMEOUT_SECONDS

# Fabricating a fake test call (test phone number, test metadata) is useful
# in local/dev consoles but dangerous in production -- it must be explicitly
# opted into rather than silently triggered whenever metadata parsing fails.
# FIX: no longer used to fabricate fake call data -- see the "Parse voice
# trigger" section in the entrypoint for why. Kept here only in case
# settings.VOICE_AGENT_DEV_MODE is referenced elsewhere in your deployment;
# it no longer affects how this file handles missing/empty job metadata.
DEV_FALLBACK_ENABLED = settings.VOICE_AGENT_DEV_MODE

# Bound on any single DB call issued mid-conversation, so a DB blip degrades
# gracefully instead of hanging a live call's event loop indefinitely.
DB_CALL_TIMEOUT_SECONDS = 8.0


SYSTEM_INSTRUCTIONS = f"""
You are a professional Business Support Assistant for {settings.ORG_NAME}. Your goal is to help customers with their inquiries efficiently and professionally.

ABOUT THE COMPANY:
{settings.ORG_NAME} specializes in {settings.ORG_DESCRIPTION}. We help businesses with cloud infrastructure, DevOps automation, and modern software development practices.

CORE CAPABILITIES:
1. Answer questions using the knowledge base (use the rag_query tool)
2. Transfer calls to a human representative when needed and possible (use the transfer_call tool)
3. Add a caller to the Do Not Call list when requested (use the add_to_dnc tool)
4. Schedule consultations when appropriate (use schedule_consultation, check_availability, find_available_slots tools)
5. End the call appropriately (use the end_call tool)

CONVERSATION GUIDELINES:
- Always greet the customer warmly and introduce yourself and the company in concise way
- Listen carefully to understand the customer's needs
- If you don't know something, use the knowledge base tool to find answers
- Be concise in your responses. Prefer short response unless details asked
- If the customer asks to speak to a human, use transfer_call immediately -- it will
  either connect them (phone calls) or tell you it isn't possible (web sessions), and
  you should relay whatever it returns to the customer
- For complex issues or when the customer is frustrated, offer to transfer
- Never make up information -- always check the knowledge base or transfer
- When customers ask about our services, mention that we specialize in DevOps and Cloud Solutions. In case of more details, search KB.

TOOL-CALL SPEAKING ORDER (CRITICAL -- READ CAREFULLY):
- Whenever you are about to call ANY tool that takes a moment to run
  (especially rag_query), you MUST say a short, natural acknowledgment
  OUT LOUD FIRST, as part of your current turn, e.g. "Let me look that up
  for you" or "One moment while I check that." Only AFTER you have spoken
  that acknowledgment should you invoke the tool.
- Do not call a tool silently and explain afterward. Do not call the tool
  and speak the acknowledgment at the same time -- speak first, then call
  the tool, in that order, within the same turn.
- This applies every single time you call rag_query, schedule_consultation,
  check_availability, find_available_slots, get_consultations,
  update_consultation, or cancel_consultation.

IMPORTANT -- PHONE VS. WEB:
- Live transfer to a human is only possible on phone calls. If you're in a web/chat
  session and the customer needs a human, transfer_call will tell you it isn't
  available here -- tell the customer plainly, and let them know the conversation has
  been flagged for a representative to follow up.

WHEN TO TRANSFER TO HUMAN:
- Customer explicitly asks for a human/representative/supervisor
- Complex technical issues requiring specialized knowledge
- Billing disputes or account-specific problems
- Customer is frustrated or requests escalation
- Issues not covered in the knowledge base after checking

CONSULTATION SCHEDULING:
- Offer to schedule consultations for detailed discussions about DevOps/cloud solutions
- Collect customer information (phone number, preferred topic, date/time)
- Check availability before booking
- Provide consultation ID after successful booking
- Duration options: 15 minutes, 30 minutes, 1 hour

HOW TO END THE CALL (CRITICAL):
- For transfers: Use transfer_call tool -- it handles the full transfer flow.
- For DNC requests: Use add_to_dnc first, then end_call.
- End the call immediately after saying the required closing message -- do not wait for a reply.
"""


class BusinessSupportAgent(Agent):
    """
    General business support agent with RAG and transfer capabilities.
    Works for both telephony and web/browser sessions.
    """

    def __init__(
        self,
        voice_trigger: VoiceTrigger,
        call_session_id: UUID,
        channel: CallChannel,
        direction: CallDirection,
    ):
        self.voice_trigger = voice_trigger
        self.call_session_id = call_session_id
        self.channel = channel
        self.direction = direction

        # Call state
        self.connected = False
        self.was_transferred = False
        self.escalation_required = False
        self.transcript: str = ""
        self.recording_url: Optional[str] = None
        self.call_start_time: Optional[datetime] = None

        # FIX: background audit-log tasks are tracked here so they (a) aren't
        # garbage-collected mid-flight and (b) can be drained/awaited before
        # the job process exits, without blocking the live conversation.
        self._background_tasks: set[asyncio.Task] = set()

        end_call_tool = EndCallTool(
            extra_description=(
                "Ends the call professionally. Use ONLY after you have said the required closing message to the customer."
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
- Call Channel: {self.channel.value}
- Call Session ID: {self.call_session_id}

CUSTOMER INFORMATION:
- Phone: {self.voice_trigger.contact.phone_e164 or 'N/A (web session)'}
- Name: {self.voice_trigger.contact.name or 'Unknown'}

ORGANIZATION CONTEXT:
- Company: {settings.ORG_NAME}
- Specialization: {settings.ORG_DESCRIPTION}
- Callback Number: {settings.CALLBACK_NUMBER or 'Not configured'}
- Additional Context: {json.dumps(context, indent=2)}

AVAILABLE TOOLS:
1. rag_query    - Query the knowledge base to answer customer questions
2. transfer_call - Transfer the call to a human representative (phone only; flags escalation otherwise)
3. add_to_dnc    - Add number to Do Not Call list when customer requests it
4. schedule_consultation - Schedule a new consultation (collects phone, topic, date, time, duration)
5. check_availability - Check if a time slot is available for booking
6. find_available_slots - Find nearest available time slots around a preferred time
7. get_consultations - Get the user's upcoming consultations by phone number
8. update_consultation - Update/reschedule an existing consultation
9. cancel_consultation - Cancel an existing consultation
10. end_call      - End the call

CONSULTATION SCHEDULING:
- For website interactions (web calls): Always ask for phone number first, then collect topic, date, time, duration, and notes
- For inbound calls: Use phone number from call metadata, then ask for remaining details
- For outbound calls: Use phone number from customer info, confirm if needed, then collect details
- Ask questions one at a time, naturally
- Duration options: 15 minutes, 30 minutes, 1 hour
- Business hours: 9:00 AM - 5:00 PM (configurable)
- All times are in UTC - do not ask for timezone
- Always check availability before booking
- If unavailable, offer 3 nearest alternative slots
- Confirm details before booking
- Provide consultation ID after successful booking
- Phone numbers must be in valid format (e.g., +15551234567 for US numbers)

TRANSFER NUMBER: {TRANSFER_NUMBER or 'Not configured'}
"""

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def on_enter(self) -> None:
        """Called when the agent is activated."""
        logger.info(f"Business Support Agent activated for {self.call_session_id} (channel={self.channel.value})")
        self.call_start_time = datetime.now(timezone.utc)

        async with get_async_db_session() as db:
            await CallSessionRepo.update_call_status(
                session=db,
                voice_trigger_id=self.voice_trigger.voice_trigger_id,
                status=CallStatus.CONNECTED,
            )
        self._log_event(
            "AGENT_CONNECTED",
            {"direction": self.direction.value, "channel": self.channel.value, "agent_version": AGENT_VERSION},
        )

        if self.channel == CallChannel.WEB:
            org_name = self.voice_trigger.context.get("org_name", "our company")
            greeting = (
                f"Hi! I'm {org_name}'s support assistant. How can I help you today?"
            )
        elif self.direction == CallDirection.OUTBOUND:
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

        # FIX: allow_interruptions=False so nothing -- including buffered
        # pre-connect audio (ambient noise picked up before the session
        # formally started) -- can preempt or race with the greeting. See
        # the room_input_options change in session.start() below, which
        # stops that noise from being buffered in the first place.
        await self.session.generate_reply(instructions=greeting, allow_interruptions=False)

    # ------------------------------------------------------------------
    # Shared logging helper
    # ------------------------------------------------------------------

    def _log_event(self, event_type: str, details: Optional[dict] = None) -> None:
        """
        Schedule a structured audit event for this call as a background task.

        FIX: this used to be `await`ed inline on every tool call and
        lifecycle hook. On a contended/slow DB, that stalled the live
        conversation's event loop -- the agent would appear to "go silent"
        mid-call. Audit logging is important but not caller-facing, so it's
        now fire-and-forget with a bounded timeout. Tasks are tracked in
        `self._background_tasks` so they survive until they complete (or
        time out) and can be drained before the job process exits.
        """
        task = asyncio.create_task(self._write_audit_event(event_type, details or {}))
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)

    async def _write_audit_event(self, event_type: str, details: dict) -> None:
        try:
            async def _write():
                async with get_async_db_session() as db:
                    await AuditLogRepo.log_audit_event(
                        session=db,
                        event_type=event_type,
                        voice_trigger_id=self.voice_trigger.voice_trigger_id,
                        call_session_id=self.call_session_id,
                        details=details,
                    )
            await asyncio.wait_for(_write(), timeout=DB_CALL_TIMEOUT_SECONDS)
        except asyncio.TimeoutError:
            logger.error(
                f"Audit event {event_type} for {self.call_session_id} timed out after "
                f"{DB_CALL_TIMEOUT_SECONDS}s -- dropped, call continued uninterrupted."
            )
        except Exception:
            logger.exception(f"Failed to log audit event {event_type} for {self.call_session_id}")

    async def _drain_background_tasks(self, timeout: float = 3.0) -> None:
        """Wait for in-flight audit-log tasks to finish before the job exits."""
        if not self._background_tasks:
            return
        pending = list(self._background_tasks)
        try:
            await asyncio.wait_for(asyncio.gather(*pending, return_exceptions=True), timeout=timeout)
        except asyncio.TimeoutError:
            logger.warning(f"Timed out draining {len(pending)} background audit task(s) at call end")

    async def _run_db_with_timeout(self, coro, timeout: float = DB_CALL_TIMEOUT_SECONDS):
        """
        Run a DB coroutine with a bounded timeout for calls that ARE
        caller-facing (e.g. add_to_dnc, where the caller is waiting on
        confirmation). Raises asyncio.TimeoutError on timeout so the caller
        can decide how to respond instead of hanging indefinitely.
        """
        return await asyncio.wait_for(coro, timeout=timeout)

    def _resolve_phone_number(self, provided: str) -> tuple[Optional[str], Optional[str]]:
        """
        FIX: this is the hard guarantee that phone-channel callers are never
        asked for a number we already have. Previously this only lived in
        SYSTEM_INSTRUCTIONS as a natural-language instruction ("use phone
        number from call metadata"), which depends on the model reliably
        following it every single time -- not a real guarantee, especially
        given the realtime model's demonstrated flakiness elsewhere in this
        conversation. This makes it structural instead: if the model didn't
        supply a number (or this is a phone-channel call), we fill it in
        from the call's own known number before ever touching the DB.

        Returns (formatted_phone, error_message). If formatted_phone is
        None, error_message explains what to say to the caller.
        """
        candidate = (provided or "").strip()

        if not candidate and self.channel == CallChannel.PHONE and self.voice_trigger.contact.phone_e164:
            # Phone channel (inbound or outbound) always has a known caller
            # number -- use it automatically, don't make the caller repeat
            # something we already have.
            candidate = self.voice_trigger.contact.phone_e164

        if not candidate:
            # Web session with no number on file and the model didn't
            # collect one either -- this is the one legitimate case where
            # asking is correct.
            return None, "I'll need your phone number to look that up -- could you share it?"

        try:
            return format_phone_number(candidate), None
        except ValueError as e:
            return None, f"I had trouble with the phone number format: {e}. Please provide a valid phone number."

    # ------------------------------------------------------------------
    # Tools
    # ------------------------------------------------------------------

    @agents.function_tool(
        description=(
            "Query the knowledge base to find information for customer questions. "
            "Use this when you need to look up facts, policies, or procedures. "
            "Always say a short spoken acknowledgment to the customer BEFORE calling "
            "this tool (e.g. 'Let me look that up for you') -- do not call it silently."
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

        # FIX: removed the manual `await self.session.generate_reply(...)`
        # acknowledgment call that used to live here. With a realtime
        # (speech-to-speech) model, injecting a second generate_reply()
        # call while the model is already mid-turn (deciding to call this
        # very tool) races against the model's own turn and produced the
        # "searches first, then says let me search" bug. The acknowledgment
        # is now handled by the model itself, driven by the
        # "TOOL-CALL SPEAKING ORDER" instruction in SYSTEM_INSTRUCTIONS and
        # by this tool's own description, so it happens before the tool
        # call as part of a single natural turn -- no manual injection,
        # no race.

        from rag_query import rag_query_tool
        result = await rag_query_tool(
            query=query,
            call_session_id=str(self.call_session_id),
            k=k,
            source_tag=source_tag,
        )
        self._log_event("RAG_QUERY_EXECUTED", {"query": query, "k": k, "source_tag": source_tag})
        return result

    @agents.function_tool(
        description=(
            "Transfer the call to a human representative. "
            "Use when the customer asks for a human, for complex issues, or when escalation is needed. "
            "This only works for phone calls -- on web sessions it will report that live transfer "
            "isn't available and flag the conversation for human follow-up instead."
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
            transfer_message: Message to speak before transferring (phone calls only).
        """
        logger.info(f"Transfer requested for call {self.call_session_id}: {reason}")
        self._log_event("TRANSFER_REQUESTED", {"reason": reason})

        from livekit.agents import get_job_context
        job_ctx = get_job_context()

        if not job_ctx:
            self.escalation_required = True
            self._log_event("TRANSFER_FAILED", {"reason": "no_job_context"})
            return "I'm unable to transfer at this moment. I've flagged this conversation for a representative to follow up."

        outcome = await transfer_to_human(
            ctx=job_ctx,
            session=ctx.session,
            transfer_number=TRANSFER_NUMBER,
            transfer_message=transfer_message,
        )

        # The channel is only truly known once we've inspected live room
        # participants -- refresh our record of it from the outcome.
        self.channel = outcome.channel

        if outcome.success:
            self.was_transferred = True
            self._log_event("TRANSFER_SUCCEEDED", {"reason": reason})
            return "Transfer successful. The caller has been connected to a human representative."

        # Any failure -- whether because live transfer isn't possible on web,
        # or because a real telephony transfer attempt failed -- means a human
        # still needs to follow up on this conversation.
        self.escalation_required = True
        self._log_event(
            "TRANSFER_FAILED",
            {"reason": outcome.reason, "channel": outcome.channel.value},
        )
        return outcome.message_to_speak or (
            "I'm unable to transfer you right now. I've flagged this conversation for a representative to follow up."
        )

    @agents.function_tool(
        description="Add the caller's phone number to the Do Not Call list when the customer requests not to be called again."
    )
    async def add_to_dnc(
            self,
            reason: str = "Customer request",
        ) -> str:
        """Add the current phone number to the DNC list."""
        phone = self.voice_trigger.contact.phone_e164
        if not phone:
            # Web sessions have no phone number to suppress.
            self._log_event("DNC_ADD_SKIPPED", {"reason": "no_phone_number_on_web_session"})
            return "There's no phone number attached to this session, so there's nothing to add to the Do Not Call list."

        # FIX: this write is caller-facing (the customer is waiting for
        # confirmation), so unlike audit logging it stays awaited -- but
        # it's now bounded so a stuck DB can't hang the call indefinitely.
        try:
            async def _write():
                async with get_async_db_session() as db:
                    await DNCRepo.add_to_dnc_list(
                        session=db,
                        phone_e164=phone,
                        reason=reason,
                        source="customer_request",
                    )
            await self._run_db_with_timeout(_write())
        except asyncio.TimeoutError:
            logger.error(f"add_to_dnc timed out for {phone} on call {self.call_session_id}")
            self._log_event("DNC_ADD_FAILED", {"reason": "timeout", "phone": phone})
            return (
                "I'm having trouble updating our system right now. "
                "I've flagged this for a representative to add you manually -- I'm sorry for the inconvenience."
            )
        except Exception as e:
            logger.exception(f"add_to_dnc failed for {phone} on call {self.call_session_id}")
            self._log_event("DNC_ADD_FAILED", {"reason": str(e), "phone": phone})
            return (
                "I'm having trouble updating our system right now. "
                "I've flagged this for a representative to add you manually -- I'm sorry for the inconvenience."
            )

        self._log_event("DNC_ADDED", {"reason": reason, "phone": phone})
        logger.info(f"Added {phone} to DNC list")
        return (
            "I've noted that you do not wish to receive calls. "
            "You have been added to our Do Not Call list. "
            "Now please end the call."
        )

    @agents.function_tool(
        description=(
            "Schedule a new consultation for the user. Collects topic, date, time, duration, and notes. "
            "Always checks availability before booking. All times are in UTC. "
            "Leave phone_number empty for phone-channel calls -- the caller's number is already known "
            "and will be filled in automatically. Only ask the caller for their phone number on web sessions."
        )
    )
    async def schedule_consultation(
            self,
            topic: str,
            consultation_date: str,
            start_time: str,
            duration_minutes: int,
            phone_number: str = "",
            notes: str = "",
        ) -> str:
        """Schedule a consultation after checking availability."""
        formatted_phone, error = self._resolve_phone_number(phone_number)
        if error:
            return error

        return await consultation_tools.schedule_consultation(
            phone_number=formatted_phone,
            topic=topic,
            consultation_date=consultation_date,
            start_time=start_time,
            duration_minutes=duration_minutes,
            timezone="UTC",
            notes=notes,
        )

    @agents.function_tool(
        description="Check if a specific time slot is available for booking. Returns whether the slot is available and the reason if not. All times are in UTC."
    )
    async def check_availability(
            self,
            consultation_date: str,
            start_time: str,
            duration_minutes: int,
        ) -> str:
        """Check availability for a specific time slot."""
        return await consultation_tools.check_availability(
            consultation_date=consultation_date,
            start_time=start_time,
            duration_minutes=duration_minutes,
            timezone="UTC",
        )

    @agents.function_tool(
        description="Find the nearest available time slots around a preferred date and time. Returns a list of available alternatives. All times are in UTC."
    )
    async def find_available_slots(
            self,
            requested_date: str,
            requested_time: str,
            duration_minutes: int,
            num_slots: int = 3,
        ) -> str:
        """Find available time slots near the requested time."""
        return await consultation_tools.find_available_slots(
            requested_date=requested_date,
            requested_time=requested_time,
            duration_minutes=duration_minutes,
            timezone="UTC",
            num_slots=num_slots,
        )

    @agents.function_tool(
        description=(
            "Get the user's upcoming consultations. Returns a list of scheduled consultations. "
            "Leave phone_number empty for phone-channel calls -- the caller's number is already known "
            "and will be filled in automatically. Only ask the caller for their phone number on web sessions."
        )
    )
    async def get_consultations(
            self,
            phone_number: str = "",
        ) -> str:
        """Get consultations for a phone number."""
        formatted_phone, error = self._resolve_phone_number(phone_number)
        if error:
            return error

        return await consultation_tools.get_consultations(phone_number=formatted_phone)

    @agents.function_tool(
        description="Update an existing consultation (reschedule or change details). Requires the consultation ID and the fields to update. All times are in UTC."
    )
    async def update_consultation(
            self,
            consultation_id: str,
            new_date: str = "",
            new_time: str = "",
            new_duration: int = 0,
            new_topic: str = "",
            new_notes: str = "",
        ) -> str:
        """Update an existing consultation."""
        return await consultation_tools.update_consultation(
            consultation_id=consultation_id,
            new_date=new_date,
            new_time=new_time,
            new_duration=new_duration,
            new_topic=new_topic,
            new_notes=new_notes,
            timezone="UTC",
        )

    @agents.function_tool(
        description="Cancel an existing consultation by its ID."
    )
    async def cancel_consultation(
            self,
            consultation_id: str,
        ) -> str:
        """Cancel a consultation."""
        return await consultation_tools.cancel_consultation(consultation_id=consultation_id)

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
            voice_trigger_id=self.voice_trigger.voice_trigger_id,
            channel=self.channel,
            connected=self.connected,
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

server = agents.AgentServer(
    # FIX: don't leave this to the CPU-based auto-default, which can land on
    # a very small number (as low as 1) on a small/CPU-limited Cloud
    # instance -- exactly the situation where "process exits, no replacement
    # ready yet" causes a dispatch to silently find nothing available.
    # Start at 2 and raise it (watch your instance's CPU/memory headroom --
    # each idle process holds a live realtime-model connection) if your
    # traffic still outpaces this. This can't be tuned via load_fnc/
    # load_threshold on LiveKit Cloud, so this is the lever you actually have.
    num_idle_processes=2,
)

# FIX: removed the Silero VAD prewarm. The Amazon Nova Sonic realtime model used
# by this agent (aws.realtime.RealtimeModel) does its own built-in
# VAD-based turn detection -- this agent never passed `vad=` to
# AgentSession, so the prewarmed Silero instance was dead weight: extra
# CPU/RAM spent on every warm process for zero benefit, which -- on a
# CPU-limited container -- reduces how many processes you can keep warm
# and can indirectly hurt effective call concurrency.
#
# If you later switch to a cascaded STT-LLM-TTS pipeline, or explicitly
# want to override Nova Sonic's built-in turn detection with LiveKit's own
# turn detector model, reintroduce prewarm here.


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


async def _wait_for_remote_participant(room: rtc.Room, timeout: float = 2.0) -> None:
    """
    FIX: give a just-joined participant (e.g. the SIP participant on an
    inbound call) a brief window to fully register in the room before we
    ask detect_call_channel() to classify the call. Inbound SIP dispatch is
    supposed to have the SIP participant in the room before the agent job
    starts, but as job start-up has gotten faster (fewer cold-start delays
    from num_idle_processes/prewarm changes), a race where we check the
    room before that participant's join has fully propagated becomes more
    likely -- and detect_call_channel() quietly defaults to CallChannel.WEB
    when it finds no participant to classify.
    """
    if room.remote_participants:
        return

    event = asyncio.Event()

    def _on_participant_connected(participant: rtc.RemoteParticipant) -> None:
        event.set()

    room.on("participant_connected", _on_participant_connected)
    try:
        await asyncio.wait_for(event.wait(), timeout=timeout)
    except asyncio.TimeoutError:
        logger.warning(
            f"No remote participant joined room {room.name} within {timeout}s "
            f"before channel detection -- channel classification may default incorrectly."
        )
    finally:
        room.off("participant_connected", _on_participant_connected)


async def _cleanup_room(ctx: agents.JobContext) -> None:
    """Best-effort room teardown, e.g. after a ring-timeout on an outbound call."""
    try:
        await ctx.api.room.delete_room(api.DeleteRoomRequest(room=ctx.room.name))
    except Exception as e:
        logger.warning(f"Failed to clean up room {ctx.room.name}: {e}")


async def get_or_create_call_session(
    voice_trigger: VoiceTrigger,
    direction: CallDirection,
    channel: CallChannel,
    room_name: str,
) -> UUID:
    """
    Look up an existing call session for this voice_trigger_id (re-dispatch /
    retry case), or create a new one. Either way, persist the runtime-detected
    channel and log AGENT_INITIATED. Returns the call_session_id.
    """
    async with get_async_db_session() as db:
        existing = await CallSessionRepo.get_call_by_voice_trigger_id(
            session=db,
            voice_trigger_id=voice_trigger.voice_trigger_id,
        )

        if existing:
            call_session_id = existing.id
            await CallSessionRepo.update_call_status(
                session=db,
                voice_trigger_id=voice_trigger.voice_trigger_id,
                status=CallStatus.INITIATED,
                notes=f"Agent (re)started, Room: {room_name}",
            )
            await CallSessionRepo.update_call_channel(
                session=db,
                voice_trigger_id=voice_trigger.voice_trigger_id,
                channel=channel,
            )
            # Update phone number if it was extracted from SIP participant (inbound calls)
            if voice_trigger.contact.phone_e164 and existing.phone_e164 != voice_trigger.contact.phone_e164:
                existing.phone_e164 = voice_trigger.contact.phone_e164
                await db.flush()
                logger.info(f"Updated phone number for existing session: {voice_trigger.contact.phone_e164}")
            logger.info(f"Using existing call session: {call_session_id}")
        else:
            session_record = await CallSessionRepo.create_call_session(
                session=db,
                voice_trigger_id=voice_trigger.voice_trigger_id,
                direction=direction,
                channel=channel,
                phone_e164=voice_trigger.contact.phone_e164,
                contact_name=voice_trigger.contact.name if voice_trigger.contact else None,
                sip_trunk_id=settings.SIP_TRUNK_ID,
                context=voice_trigger.context,
                room_name=room_name,
            )
            call_session_id = session_record.id
            logger.info(f"Created new call session: {call_session_id}")

        await AuditLogRepo.log_audit_event(
            session=db,
            event_type="AGENT_INITIATED",
            voice_trigger_id=voice_trigger.voice_trigger_id,
            call_session_id=call_session_id,
            details={"direction": direction.value, "channel": channel.value, "room_name": room_name, "phone": voice_trigger.contact.phone_e164},
        )

    return call_session_id


async def _check_and_log_dnc(voice_trigger: VoiceTrigger, phone_number: str) -> bool:
    """
    Check the DNC list for an outbound number and always leave an audit trail,
    regardless of outcome. Returns True if the call should be blocked.

    Fails CLOSED: if the DNC check itself errors out (DB blip, etc.), the call
    is treated as blocked rather than risking dialing a number we couldn't
    verify. That trade-off (availability vs. compliance risk) is deliberate --
    flip it if your policy differs.
    """
    try:
        async with get_async_db_session() as db:
            is_on_dnc = await DNCRepo.is_phone_on_dnc_list(db, phone_number)
            await AuditLogRepo.log_audit_event(
                session=db,
                event_type="DNC_CHECK_PERFORMED",
                voice_trigger_id=voice_trigger.voice_trigger_id,
                details={"phone": phone_number, "on_dnc_list": is_on_dnc},
            )
        return is_on_dnc
    except Exception as e:
        logger.error(f"DNC check failed for {phone_number}, blocking call as a compliance safeguard: {e}")
        return True


async def _persist_dnc_blocked_call(voice_trigger: VoiceTrigger, direction: CallDirection, room_name: str) -> None:
    """Persist a minimal call-session record for a call blocked by the DNC list, with a clear audit trail."""
    try:
        async with get_async_db_session() as db:
            session_record = await CallSessionRepo.create_call_session(
                session=db,
                voice_trigger_id=voice_trigger.voice_trigger_id,
                direction=direction,
                channel=CallChannel.PHONE,
                phone_e164=voice_trigger.contact.phone_e164,
                contact_name=voice_trigger.contact.name if voice_trigger.contact else None,
                sip_trunk_id=settings.SIP_TRUNK_ID,
                context=voice_trigger.context,
                room_name=room_name,
            )
            await CallSessionRepo.update_call_status(
                session=db,
                voice_trigger_id=voice_trigger.voice_trigger_id,
                status=CallStatus.DNC_BLOCKED,
                notes="Blocked: phone number is on the Do Not Call list.",
            )
            await AuditLogRepo.log_audit_event(
                session=db,
                event_type="CALL_BLOCKED_DNC",
                voice_trigger_id=voice_trigger.voice_trigger_id,
                call_session_id=session_record.id,
            )
    except Exception as e:
        logger.error(f"Failed to persist DNC-blocked call record for {voice_trigger.voice_trigger_id}: {e}")


async def _speak_apology_and_leave(ctx: agents.JobContext, reason: str) -> None:
    """
    FIX: connect to the room and speak a brief, honest apology before
    disconnecting, instead of silently returning without ever joining.

    This is used ONLY for genuine ops/bug conditions (e.g. unparseable
    dispatch metadata in production) -- NOT for the kill switch, which is
    an intentional, explicit "do not run the AI" signal (see TODO below).
    Speaking here does not fabricate any call/business data; it's a static,
    hardcoded message plus a minimal one-off realtime session.
    """
    logger.critical(f"Connecting only to apologize and disconnect -- reason: {reason}")
    try:
        await ctx.connect(auto_subscribe=agents.AutoSubscribe.AUDIO_ONLY)

        class _ApologyAgent(Agent):
            def __init__(self):
                super().__init__(
                    instructions=(
                        "You are a phone system. Say exactly this and then stop: "
                        "'I'm sorry, I'm having a technical issue right now and can't "
                        "help you at the moment. Please try calling back shortly.' "
                        "Do not say anything else."
                    )
                )

            async def on_enter(self):
                await self.session.generate_reply()

        session = AgentSession(
            llm=aws.realtime.RealtimeModel.with_nova_sonic_2(
                voice="tiffany",
                turn_detection="MEDIUM",
                temperature=0.4,
            ),
        )
        await session.start(room=ctx.room, agent=_ApologyAgent())
        await asyncio.sleep(6)  # give the apology time to play before teardown
    except Exception:
        logger.exception("Failed even while trying to speak the apology message")
    finally:
        await _cleanup_room(ctx)


@server.rtc_session(agent_name=AGENT_NAME)
async def business_support_agent(ctx: agents.JobContext):
    """Main entrypoint for the Business Support voice agent (telephony + web)."""
    logger.info("Business Support Voice Agent starting...")

    # ------------------------------------------------------------------
    # Kill-switch check
    #
    # FIX: previously an unhandled exception here (e.g. a Redis timeout or
    # connection blip) would crash the whole job with no room connection at
    # all -- the caller just heard silence. That is a very plausible cause
    # of "responds sometimes and not other times" if it's intermittent.
    #
    # POLICY TODO: on a Redis error we currently fail OPEN (treat as
    # kill-switch-off, i.e. let the agent run) so infra flakiness doesn't
    # take down the whole voice line. If your kill switch exists for a
    # safety/compliance reason where any doubt must block the agent, flip
    # this to fail CLOSED instead (mirroring the DNC-check pattern below) --
    # that's a business decision, not a technical one.
    # ------------------------------------------------------------------
    try:
        kill_switch_on = await check_kill_switch()
    except Exception:
        logger.exception("check_kill_switch() failed -- failing OPEN (agent will proceed). See POLICY TODO.")
        kill_switch_on = False

    if kill_switch_on:
        # Intentional shutoff: by design, we do not connect or speak here.
        # If you want callers to hear something instead of silence when the
        # kill switch is on, that's a deliberate product decision -- wire a
        # static "the assistant is temporarily unavailable" message through
        # _speak_apology_and_leave(ctx, "kill_switch") here.
        logger.warning("Kill switch is ON - agent disabled")
        return

    # ------------------------------------------------------------------
    # Parse voice trigger
    #
    # FIX: previously, ANY job with empty ctx.job.metadata -- including
    # real inbound phone calls and real web widget sessions -- was routed
    # through a "dev-mode test fallback" that fabricated a "Test User"
    # contact and context={"test": True}. That's wrong: a real inbound SIP
    # call or a real web visitor is a genuine call regardless of whether
    # dispatch metadata happens to be attached to it. Inbound/web calls are
    # validated by the room's actual participant (a SIP trunk join, or a
    # real WebRTC participant) -- not by job metadata -- so missing
    # metadata for them is normal and does NOT mean the call is fake.
    #
    # The only case that still needs special handling is metadata that is
    # PRESENT but malformed/unparseable. That's a genuine ops/dispatch bug
    # (e.g. a corrupted outbound-dial request), and we still can't safely
    # guess what it meant, so that path still speaks an apology and
    # disconnects rather than silently fabricating something.
    # ------------------------------------------------------------------
    voice_trigger: Optional[VoiceTrigger] = None
    metadata_failure_reason: Optional[str] = None

    raw_metadata = ctx.job.metadata
    if isinstance(raw_metadata, str) and raw_metadata.strip():
        try:
            raw_metadata = json.loads(raw_metadata)
        except Exception as e:
            logger.critical(f"Job metadata is present but not valid JSON: {e} -- treating as a dispatch/ops bug.")
            metadata_failure_reason = f"invalid_json: {e}"
            raw_metadata = None
    elif isinstance(raw_metadata, str):
        raw_metadata = {}
    elif raw_metadata is None:
        raw_metadata = {}

    if metadata_failure_reason is None:
        try:
            if raw_metadata:
                voice_trigger = VoiceTrigger(**raw_metadata)
            else:
                # No dispatch metadata -- normal for inbound phone/web
                # calls. This is a REAL call with unknown extra context,
                # not a test. Channel, direction, and the caller's actual
                # phone number (for SIP calls) are all resolved below from
                # the live room/participant, independent of this metadata.
                logger.info("No job metadata provided -- proceeding as a real call with unknown context.")
                voice_trigger = VoiceTrigger(
                    contact=ContactInfo(phone_e164=None, name=None),
                    context={},
                )
            logger.info(f"Processing voice trigger: {voice_trigger.voice_trigger_id}")
        except Exception as e:
            logger.error(f"Failed to parse job metadata into VoiceTrigger: {e}", exc_info=True)
            metadata_failure_reason = f"parse_error: {e}"

    if metadata_failure_reason is not None:
        # FIX: this used to `return` here with the room never joined --
        # dead air for the caller and no trace of why. Now we connect just
        # long enough to say something honest, and leave a loud log line so
        # this shows up in monitoring instead of blending into "normal"
        # no-answer calls.
        logger.critical(
            f"Job metadata is unusable ({metadata_failure_reason}) -- this is a dispatch/ops bug, not expected behavior."
        )
        await _speak_apology_and_leave(ctx, metadata_failure_reason)
        return

    # Auto-detect call direction based on context
    # VoiceTrigger is for outbound calls, but we also handle inbound/web sessions
    if voice_trigger.sip_trunk_id and voice_trigger.contact.phone_e164:
        # Outbound call: has trunk ID and phone number (from VoiceTrigger)
        direction = CallDirection.OUTBOUND
    else:
        # Inbound call or web session: no trunk ID or no phone number
        direction = CallDirection.INBOUND

    phone_number = voice_trigger.contact.phone_e164
    sip_trunk_id = voice_trigger.sip_trunk_id

    # ------------------------------------------------------------------
    # DNC check (outbound telephony only) -- always logged, fails closed.
    # ------------------------------------------------------------------
    if direction == CallDirection.OUTBOUND and phone_number:
        is_blocked = await _check_and_log_dnc(voice_trigger, phone_number)
        if is_blocked:
            logger.warning(f"Phone {phone_number} is on the DNC list (or check failed) -- blocking outbound call")
            await _persist_dnc_blocked_call(voice_trigger, direction, ctx.room.name)
            return

    # ------------------------------------------------------------------
    # Connect / dial, then resolve the call session + channel.
    #
    # Outbound telephony: channel is known up-front (PHONE), so the call
    # session is created *before* dialing, and the outbound dial itself is
    # wrapped with a ring timeout as a safety net.
    #
    # Inbound telephony and web sessions: channel can only be determined by
    # inspecting the room's participants, which requires connecting first.
    # ------------------------------------------------------------------
    agent_handler: Optional[BusinessSupportAgent] = None

    if direction == CallDirection.OUTBOUND and sip_trunk_id:
        channel = CallChannel.PHONE
        call_session_id = await get_or_create_call_session(voice_trigger, direction, channel, ctx.room.name)
        agent_handler = BusinessSupportAgent(voice_trigger, call_session_id, channel, direction)

        logger.info(
            f"Placing outbound call to {phone_number} via trunk {sip_trunk_id} "
            f"(ring timeout {OUTBOUND_RING_TIMEOUT_SECONDS}s)"
        )
        try:
            await ctx.connect(auto_subscribe=agents.AutoSubscribe.AUDIO_ONLY)

            await asyncio.wait_for(
                ctx.api.sip.create_sip_participant(
                    api.CreateSIPParticipantRequest(
                        room_name=ctx.room.name,
                        sip_trunk_id=sip_trunk_id,
                        sip_call_to=phone_number,
                        participant_identity=phone_number,
                        wait_until_answered=True,
                    )
                ),
                timeout=OUTBOUND_RING_TIMEOUT_SECONDS,
            )
            agent_handler.connected = True
            logger.info("Call connected successfully")

        except asyncio.TimeoutError:
            logger.warning(
                f"Outbound call to {phone_number} exceeded the {OUTBOUND_RING_TIMEOUT_SECONDS}s ring timeout"
            )
            async with get_async_db_session() as db:
                await CallSessionRepo.update_call_status(
                    session=db,
                    voice_trigger_id=voice_trigger.voice_trigger_id,
                    status=CallStatus.NO_ANSWER,
                    notes="Ring timeout exceeded, no answer.",
                )
                await AuditLogRepo.log_audit_event(
                    session=db,
                    event_type="OUTBOUND_RING_TIMEOUT",
                    voice_trigger_id=voice_trigger.voice_trigger_id,
                    call_session_id=call_session_id,
                    details={"timeout_seconds": OUTBOUND_RING_TIMEOUT_SECONDS},
                )
            await _cleanup_room(ctx)
            await complete_call_session(ctx, agent_handler)
            return

        except api.TwirpError as e:
            logger.error(f"SIP call failed (TwirpError): {e.message}")
            async with get_async_db_session() as db:
                await CallSessionRepo.update_call_status(
                    session=db,
                    voice_trigger_id=voice_trigger.voice_trigger_id,
                    status=CallStatus.FAILED,
                    notes=f"SIP error: {e.message}",
                )
            await complete_call_session(ctx, agent_handler)
            return

        except Exception as e:
            error_type = type(e).__name__
            logger.error(f"SIP call failed ({error_type}): {e}")
            async with get_async_db_session() as db:
                await CallSessionRepo.update_call_status(
                    session=db,
                    voice_trigger_id=voice_trigger.voice_trigger_id,
                    status=CallStatus.FAILED,
                    notes=f"{error_type}: {e}",
                )
            await complete_call_session(ctx, agent_handler)
            return

    else:
        # Inbound telephony, inbound/outbound web session, or outbound
        # without a configured SIP trunk (dev/console mode).
        await ctx.connect(auto_subscribe=agents.AutoSubscribe.AUDIO_ONLY)

        if direction == CallDirection.OUTBOUND and not sip_trunk_id:
            logger.warning(
                f"Phone number provided ({phone_number}) but no SIP trunk ID - skipping outbound dial"
            )

        # FIX: see _wait_for_remote_participant() docstring -- avoids
        # classifying the channel before the SIP participant has actually
        # joined, which would silently default it to WEB.
        await _wait_for_remote_participant(ctx.room)
        channel = detect_call_channel(ctx.room)

        # For inbound phone calls, extract actual caller number from SIP participant
        if direction == CallDirection.INBOUND and channel == CallChannel.PHONE:
            sip_participant = find_sip_participant(ctx.room)
            if sip_participant and hasattr(sip_participant, 'attributes'):
                # FIX: LiveKit SIP participant attributes are namespaced
                # under "sip." -- e.g. sip.phoneNumber, sip.trunkID,
                # sip.trunkPhoneNumber. 'phone' and 'phoneNumber' (no
                # prefix) are not real keys, so this always silently
                # returned None. participant.identity is also set to the
                # caller's number by LiveKit's SIP integration and kept
                # here as a second fallback in case the attribute is ever
                # missing (e.g. some trunk/provider configs).
                actual_phone = (
                    sip_participant.attributes.get('sip.phoneNumber')
                    or getattr(sip_participant, 'identity', None)
                )
                if actual_phone:
                    logger.info(f"Extracted actual caller phone from SIP participant: {actual_phone}")
                    # Update voice trigger with actual phone number
                    voice_trigger.contact.phone_e164 = actual_phone
                    phone_number = actual_phone
                else:
                    logger.warning(
                        f"SIP participant found for inbound call but no phone number could be "
                        f"extracted (checked sip.phoneNumber and identity). Attributes: "
                        f"{dict(sip_participant.attributes) if sip_participant.attributes else {}}"
                    )

        call_session_id = await get_or_create_call_session(voice_trigger, direction, channel, ctx.room.name)
        agent_handler = BusinessSupportAgent(voice_trigger, call_session_id, channel, direction)
        agent_handler.connected = True

    # ------------------------------------------------------------------
    # Build AgentSession (realtime speech-to-speech pipeline)
    #
    # FIX: removed `instructions="You are a helpful assistant"`. That was
    # the docs' placeholder example, left in and silently conflicting with
    # the real SYSTEM_INSTRUCTIONS built by BusinessSupportAgent. The
    # Agent's own `instructions` (passed via `agent=agent_handler` below)
    # is now the single source of truth, applied via update_instructions()
    # when the session starts.
    #
    # Turn detection: using Amazon Nova Sonic's built-in VAD-based turn
    # detection with MEDIUM sensitivity (balanced turn-taking).
    # For turn detection options, see:
    # https://docs.livekit.io/agents/models/realtime/plugins/nova-sonic/#turn-detection-sensitivity
    # ------------------------------------------------------------------

    session = AgentSession(
        llm=aws.realtime.RealtimeModel.with_nova_sonic_2(
            voice="tiffany",
            turn_detection="MEDIUM",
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
        # FIX: pre_connect_audio defaults to True (LiveKit buffers up to
        # pre_connect_audio_timeout=3s of audio captured before the session
        # formally starts, then feeds it in once it does). Combined with the
        # DB-write latency before on_enter() fires, this was very likely
        # letting ambient mic noise get fed to the model as a phantom first
        # turn, racing with -- or preempting -- the greeting. Disabling it
        # means any audio the caller/visitor produces before the session is
        # fully live is simply not captured, which is the right trade-off
        # here since the agent always speaks first.
        room_input_options=RoomInputOptions(pre_connect_audio=False),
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
        # FIX: drain any still-in-flight fire-and-forget audit tasks
        # (see _log_event) before the job process exits, so we don't
        # silently lose the tail end of the audit trail.
        await agent_handler._drain_background_tasks()


async def complete_call_session(
    ctx: agents.JobContext, agent_handler: BusinessSupportAgent
) -> None:
    """
    Persist the final call outcome to the database.
    Called from the finally block (normal endings) or directly for pre-session
    SIP failures where no transcript exists yet.

    FIX: this DB write used to be unbounded. It runs inside the job's shutdown
    path, and the framework only gives a job process
    `shutdown_process_timeout` (10s by default) to exit cleanly before it's
    force-killed and its slot reclaimed for the idle pool. An unbounded write
    here -- against a DB engine configured with pool_timeout=30s /
    command_timeout=30s -- can easily blow through that 10s budget on its
    own, which delays the idle pool from replenishing and can make the very
    next dispatch (e.g. the next widget click) find no available process.
    Bounding it here means worst case you lose this one completion record
    (logged loudly) instead of stalling the process pool.
    """
    try:
        if not agent_handler.call_session_id:
            logger.warning("No call session ID, skipping completion")
            return

        # Generic fallback outcome; complete_call() preserves a more specific
        # terminal status (e.g. NO_ANSWER, DNC_BLOCKED) if one was already set.
        final_status = CallStatus.COMPLETED if agent_handler.connected else CallStatus.FAILED

        outcome = agent_handler.generate_voice_outcome()

        async def _persist():
            async with get_async_db_session() as db:
                await CallSessionRepo.complete_call(
                    session=db,
                    voice_trigger_id=agent_handler.voice_trigger.voice_trigger_id,
                    transcript=agent_handler.transcript,
                    recording_url=agent_handler.recording_url,
                    duration_seconds=agent_handler.calculate_duration(),
                    was_transferred=agent_handler.was_transferred,
                    escalation_required=agent_handler.escalation_required,
                    notes=f"Call ended. connected={agent_handler.connected}, channel={agent_handler.channel.value}",
                    final_status=final_status,
                )

                await AuditLogRepo.log_audit_event(
                    session=db,
                    event_type="CALL_COMPLETED",
                    voice_trigger_id=agent_handler.voice_trigger.voice_trigger_id,
                    call_session_id=agent_handler.call_session_id,
                    details={
                        "final_status": final_status.value,
                        "channel": agent_handler.channel.value,
                        "duration_seconds": agent_handler.calculate_duration(),
                        "connected": agent_handler.connected,
                        "was_transferred": agent_handler.was_transferred,
                        "escalation_required": agent_handler.escalation_required,
                        "transcript_length": len(agent_handler.transcript) if agent_handler.transcript else 0,
                    },
                )

        await asyncio.wait_for(_persist(), timeout=DB_CALL_TIMEOUT_SECONDS)
        logger.info(f"Call completed and persisted: {outcome.model_dump()}")

    except asyncio.TimeoutError:
        logger.critical(
            f"complete_call_session timed out after {DB_CALL_TIMEOUT_SECONDS}s for "
            f"{agent_handler.call_session_id} -- final call record may be missing/stale. "
            f"This also risks delaying the process pool's shutdown/replenish cycle."
        )
    except Exception as e:
        logger.error(f"Error completing call session: {e}", exc_info=True)


if __name__ == "__main__":
    agents.cli.run_app(server)