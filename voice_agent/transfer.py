"""
Call Transfer Tool
Enables transferring calls to human agents via SIP transfer
"""

import logging
from typing import Optional
from dataclasses import dataclass

from livekit import api
from livekit.protocol.sip import SIPMediaEncryption

logger = logging.getLogger(__name__)


@dataclass
class TransferConfig:
    """Configuration for call transfer"""
    destination_number: str
    destination_name: Optional[str] = None
    transfer_message: str = "Please hold while I transfer you to a representative."
    wait_for_answer: bool = True
    timeout_seconds: int = 30


async def transfer_call(
    ctx,
    config: TransferConfig,
    livekit_api_key: str,
    livekit_api_secret: str,
    livekit_url: str
) -> dict:
    """
    Transfer an active call to a human agent.
    
    Args:
        ctx: JobContext or room context
        config: Transfer configuration
        livekit_api_key: LiveKit API key
        livekit_api_secret: LiveKit API secret
        livekit_url: LiveKit URL
        
    Returns:
        Dict with transfer result
    """
    try:
        # Initialize LiveKit API
        lk_api = api.LiveKitAPI(
            url=livekit_url,
            api_key=livekit_api_key,
            api_secret=livekit_api_secret
        )
        
        room_name = ctx.room.name
        
        logger.info(f"Transferring call from room {room_name} to {config.destination_number}")
        
        # Transfer the SIP participant
        # Format transfer_to as tel: URI as required by LiveKit
        transfer_to_uri = f"tel:{config.destination_number}"
        
        transfer_request = api.TransferSIPParticipantRequest(
            room_name=room_name,
            participant_identity=ctx.room.name,  # The phone number participant
            transfer_to=transfer_to_uri,
            # Optional: play dial tone or message
            play_dialtone=True,
        )
        
        # Execute transfer
        response = await lk_api.sip.transfer_sip_participant(transfer_request)
        
        logger.info(f"Transfer initiated: {response}")
        
        await lk_api.aclose()
        
        return {
            "success": True,
            "transfer_to": config.destination_number,
            "room_name": room_name,
            "message": config.transfer_message
        }
        
    except api.TwirpError as e:
        logger.error(f"Transfer failed (TwirpError): {e.message}")
        return {
            "success": False,
            "error": f"Transfer failed: {e.message}",
            "transfer_to": config.destination_number
        }
        
    except Exception as e:
        logger.error(f"Transfer failed: {e}")
        return {
            "success": False,
            "error": str(e),
            "transfer_to": config.destination_number
        }


async def transfer_call_with_fallback(
    ctx,
    config: TransferConfig,
    fallback_message: str,
    livekit_api_key: str,
    livekit_api_secret: str,
    livekit_url: str
) -> dict:
    """
    Transfer call with fallback message on failure
    """
    result = await transfer_call(
        ctx, config, livekit_api_key, livekit_api_secret, livekit_url
    )
    
    if not result["success"]:
        result["fallback_message"] = fallback_message
    
    return result
