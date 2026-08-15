"""
Call Transfer & Channel Detection Utilities

Shared helpers for:
  1. Detecting whether the current room participant is on telephony (SIP) or
     web (WebRTC/browser) -- used both for persisting the call channel and
     for deciding whether a live transfer is even possible.
  2. Transferring an active telephony call to a human agent via SIP REFER.

Web/WebRTC callers have no SIP leg, so there is nothing to REFER -- live
transfer is a telephony-only capability. For web sessions, callers are told
transfer isn't available in-session and the call is flagged for human
follow-up (escalation) instead.
"""
from dotenv import load_dotenv
load_dotenv()

import logging
from dataclasses import dataclass
from typing import Optional

from livekit import api, rtc
from livekit.agents import JobContext, AgentSession

from models import CallChannel

logger = logging.getLogger(__name__)


def find_sip_participant(room: rtc.Room) -> Optional[rtc.RemoteParticipant]:
    """
    Return the active SIP participant in the room, if any.

    A SIP participant is only present for telephony calls (an inbound caller
    who dialed in through a SIP trunk, or an outbound callee we dialed out
    to). Browser/WebRTC callers show up with PARTICIPANT_KIND_STANDARD
    instead, so their absence is what tells us this is a web session.
    """
    return next(
        (
            p for p in room.remote_participants.values()
            if p.kind == rtc.ParticipantKind.PARTICIPANT_KIND_SIP
        ),
        None,
    )


def detect_call_channel(room: rtc.Room) -> CallChannel:
    """
    Infer whether the current room participant is on phone or web.

    This is a runtime check against actual room state rather than trusting
    dispatch metadata, since metadata can be missing, stale, or simply wrong.
    """
    return CallChannel.PHONE if find_sip_participant(room) is not None else CallChannel.WEB


@dataclass
class TransferOutcome:
    """Result of a transfer attempt."""
    success: bool
    channel: CallChannel
    reason: Optional[str] = None            # machine-readable failure reason, for logging
    message_to_speak: Optional[str] = None  # what the agent should tell the customer on failure


async def transfer_to_human(
    ctx: JobContext,
    session: AgentSession,
    transfer_number: str,
    transfer_message: str,
) -> TransferOutcome:
    """
    Attempt to transfer the active call to a human agent.

    Telephony calls are transferred via a SIP REFER against the caller's SIP
    participant. Web/WebRTC callers have no SIP leg to REFER, so this always
    fails fast for them with a clear, actionable reason rather than trying
    (and silently failing) a SIP operation that could never succeed.
    """
    sip_participant = find_sip_participant(ctx.room)

    if sip_participant is None:
        logger.info("Transfer requested but no SIP participant is present -- web session")
        return TransferOutcome(
            success=False,
            channel=CallChannel.WEB,
            reason="live_transfer_unavailable_on_web",
            message_to_speak=(
                "I'm not able to connect you to a live representative in this chat. "
                "I've flagged this conversation so a member of our team can follow up with you directly."
            ),
        )

    if not transfer_number:
        logger.warning("Transfer requested but no transfer number is configured")
        return TransferOutcome(
            success=False,
            channel=CallChannel.PHONE,
            reason="transfer_number_not_configured",
            message_to_speak=(
                "Transfer isn't available right now. Let me take your information and "
                "have someone call you back."
            ),
        )

    # Speak the transfer message and let it finish before the SIP REFER fires,
    # otherwise the caller can be transferred mid-sentence.
    await session.generate_reply(instructions=transfer_message)

    try:
        await ctx.api.sip.transfer_sip_participant(
            api.TransferSIPParticipantRequest(
                room_name=ctx.room.name,
                participant_identity=sip_participant.identity,
                transfer_to=f"tel:{transfer_number}",
                play_dialtone=False,
            )
        )
        logger.info(f"SIP transfer succeeded for participant {sip_participant.identity}")
        return TransferOutcome(success=True, channel=CallChannel.PHONE)

    except api.TwirpError as e:
        logger.error(f"SIP transfer failed (TwirpError): {e.message}")
        return TransferOutcome(
            success=False,
            channel=CallChannel.PHONE,
            reason=f"twirp_error: {e.message}",
            message_to_speak=(
                "I'm having trouble connecting you to a representative. "
                "Let me take your information and have someone call you back."
            ),
        )
    except Exception as e:
        logger.error(f"SIP transfer failed: {e}")
        return TransferOutcome(
            success=False,
            channel=CallChannel.PHONE,
            reason=f"error: {e}",
            message_to_speak=(
                "I'm having trouble connecting you to a representative. "
                "Let me take your information and have someone call you back."
            ),
        )