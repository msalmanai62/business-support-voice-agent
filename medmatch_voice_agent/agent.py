"""
MedMatch Voice Agent
Core agent implementation using LiveKit Agents framework
"""

import hashlib
import json
import logging
import time
from datetime import datetime
from typing import Optional
from dotenv import load_dotenv
import os

load_dotenv('.env')

from livekit import api
from livekit import agents
from livekit.agents import (
    AgentServer,
    AgentSession,
    Agent,
    room_io,
    JobProcess,
)
from livekit.plugins import deepgram, cartesia, silero, google

from medmatch_voice_agent.models import (
    VoiceTrigger, 
    VoiceOutcome, 
    AuditInfo, 
    Disposition,
)
from medmatch_voice_agent.script_registry import get_script, is_script_allowed, GLOBAL_RULES
from livekit.plugins.turn_detector.english import EnglishModel


logger = logging.getLogger(__name__)

class MedMatchAgent:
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
        
        # Track conversation for audit
        self.conversation_transcript = []
        
    def build_system_prompt(self) -> str:
        """
        Build the system prompt combining global rules with script-specific instructions
        """
        script_instructions = f"""
SCRIPT: {self.script_def.name}
PURPOSE: {self.script_def.purpose}

OPENING: 
{self.script_def.format_opening(self.context)}

MAIN QUESTIONS:
{json.dumps(self.script_def.questions, indent=2)}

VOICEMAIL MESSAGE:
{self.script_def.format_voicemail(self.context)}

ALLOWED DISPOSITIONS:
{[d.value for d in self.script_def.allowed_dispositions]}

ESCALATION CRITERIA:
{self.script_def.escalation_criteria}
"""
        
        return f"""
{GLOBAL_RULES}

{script_instructions}

CRITICAL INSTRUCTIONS:
1. Follow the script EXACTLY - no improvisation
2. Use only the allowed dispositions for this script
3. Call end_call() immediately when you determine the disposition
4. If conversation goes off-script, call escalate() immediately
5. Keep responses brief and professional
6. Never share or ask for PHI
"""

    def create_agent_class(self) -> type[Agent]:
        """Create agent class with function tools"""
        medmatch_agent = self
        
        class MedMatchVoiceAgent(Agent):
            def __init__(self):
                super().__init__(
                    instructions=medmatch_agent.build_system_prompt(),
                    tools=[
                        medmatch_agent._end_call_function(),
                        medmatch_agent._escalate_function(),
                        medmatch_agent._resend_link_function(),
                        medmatch_agent._detected_voicemail_function()
                    ]
                )
        
        return MedMatchVoiceAgent

    def _end_call_function(self):
        """Function tool for ending the call with disposition"""
        
        @agents.function_tool(
            description="End the call with the determined disposition. Call this immediately when you have determined the correct disposition from the allowed list."
        )
        async def end_call(
            disposition: str,
            notes: Optional[str] = None
        ):
            """End the call with a specific disposition"""
            try:
                # Validate disposition is allowed for this script
                disp_enum = Disposition(disposition)
                if disp_enum not in self.script_def.allowed_dispositions:
                    return f"Error: {disposition} not allowed for script {self.script_def.script_id}"
                
                self.disposition = disp_enum
                logger.info(f"Call ending with disposition: {disposition}, notes: {notes}")
                
                # Hang up the call
                await self._hangup_call()
                
                return f"Call ended with disposition: {disposition}"
                
            except ValueError:
                return f"Error: Invalid disposition {disposition}"
        
        return end_call

    def _escalate_function(self):
        """Function tool for escalating to human"""
        
        @agents.function_tool(
            description="Escalate the call to human review when PHI is requested, clinical questions asked, or conversation goes off-script"
        )
        async def escalate(reason: str):
            """Escalate call to human review"""
            self.escalation_required = True
            self.disposition = Disposition.ESCALATION_REQUIRED
            
            logger.warning(f"Call escalated: {reason}")
            
            # End the call after escalation
            await self._hangup_call()
            
            return f"Call escalated: {reason}"
        
        return escalate

    def _resend_link_function(self):
        """Function tool for recording link resend requests"""
        
        @agents.function_tool(
            description="Record that the caller wants the secure link resent via a specific channel (fax, email, sms)"
        )
        async def resend_link(channel: str):
            """Record request to resend secure link"""
            channel_mapping = {
                "fax": [Disposition.REQUEST_FAX, Disposition.RESEND_FAX, Disposition.WORKBOARD_INTEREST_FAX],
                "email": [Disposition.RESEND_EMAIL, Disposition.RESEND_ACTIVATION_EMAIL, Disposition.WORKBOARD_INTEREST_EMAIL],
                "sms": [Disposition.RESEND_PATIENT_LINK_SMS],
                "text": [Disposition.RESEND_PATIENT_LINK_SMS]
            }
            
            channel_lower = channel.lower()
            if channel_lower in channel_mapping:
                possible_dispositions = channel_mapping[channel_lower]
                # Find the disposition that's allowed for this script
                for disp in possible_dispositions:
                    if disp in self.script_def.allowed_dispositions:
                        self.disposition = disp
                        await self._hangup_call()
                        return f"Recording request to resend link via {channel}"
            
            return f"Unable to process resend request for channel: {channel}"
        
        return resend_link

    def _detected_voicemail_function(self):
        """Function tool for handling voicemail detection"""
        
        @agents.function_tool(
            description="Call this tool if you detect a voicemail system, AFTER hearing the voicemail greeting"
        )
        async def detected_voicemail():
            """Handle voicemail detection and leave message"""
            self.voicemail_left = True
            self.disposition = Disposition.VOICEMAIL_LEFT
            
            # The LLM should leave the voicemail message using the template
            return "Leave the voicemail message now using the provided template, then I will end the call."
        
        return detected_voicemail

    async def _hangup_call(self):
        """Hang up the call by deleting the room"""
        try:
            from livekit.agents import get_job_context
            ctx = get_job_context()
            if ctx is not None:
                await ctx.api.room.delete_room(
                    api.DeleteRoomRequest(room=ctx.room.name)
                )
        except Exception as e:
            logger.error(f"Error hanging up call: {e}")

    def generate_transcript_hash(self, transcript: str) -> str:
        """Generate SHA-256 hash of transcript for audit"""
        return hashlib.sha256(transcript.encode('utf-8')).hexdigest()

    async def generate_voice_outcome(self, transcript: str = "") -> VoiceOutcome:
        """Generate the voice outcome event"""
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
            timestamp=datetime.utcnow().isoformat() + "Z",
            audit=AuditInfo(
                agent_version="voice-agent-1.0.0",
                transcript_hash=self.generate_transcript_hash(transcript),
                recording_enabled=False
            )
        )


# Create the agent server
server = AgentServer()


def prewarm(proc: JobProcess):
    """Prewarm models and connections for faster response times"""
    # Preload VAD model with optimized settings for faster detection
    vad = silero.VAD.load(
        min_speech_duration = 0.05,
        min_silence_duration = 0.2,
        )
    proc.userdata["vad"] = vad


    proc.userdata['llm'] = google.LLM(
            model="gemini-2.5-flash-lite",
            thinking_config={
                'include_thoughts': False,
                'thinking_budget': 0
            }
        ),
    

    # Preload and cache STT connection with streaming optimizations
    proc.userdata["stt"] = deepgram.STT(
        model="nova-3",
        language="multi",
        interim_results=True,   # Enable streaming results
        punctuate=True,
        smart_format=True,      # Faster processing
        endpointing_ms=200,        # Faster endpoint detection (ms)
        vad_events=True,        # Enable VAD events for faster processing
    )
    
    # Preload and cache TTS connection with speed optimizations
    proc.userdata["tts"] = cartesia.TTS(
        model='sonic-2',
        encoding = "pcm_s16le",
        # Additional speed optimizations
        sample_rate=16000,
        speed=1.0,              # Slightly faster speech
        emotion=["Neutral"],    # Single emotion for faster processing
    )

server.setup_fnc = prewarm

@server.rtc_session(agent_name="medmatch-voice-agent")
async def medmatch_agent(ctx: agents.JobContext):
    """
    Main entrypoint for the MedMatch voice agent
    """
    logger.info("MedMatch Voice Agent starting...")
    
    # Parse the voice trigger from job metadata
    try:
        voice_trigger = VoiceTrigger.from_json(ctx.job.metadata)
        logger.info(f"Processing voice trigger for script: {voice_trigger.script_id}")
    except Exception as e:
        logger.warning(f"Failed to parse voice trigger. It may be console mode")
        with open('example_voice_trigger.json', 'r') as f:
            voice_trigger = json.load(f)
            voice_trigger = VoiceTrigger.from_json(json.dumps(voice_trigger))
        # return
    
    # Validate script is allowed
    if not is_script_allowed(voice_trigger.script_id):
        logger.error(f"Script {voice_trigger.script_id} not in approved registry")
        return
    
    # Create the agent
    agent_handler = MedMatchAgent(voice_trigger)
    
    # If a phone number was provided, place an outbound call
    phone_number = voice_trigger.contact.phone_e164
    sip_trunk_id = voice_trigger.sip_trunk_id
    
    if phone_number and sip_trunk_id:
        logger.info(f"Placing outbound call to {phone_number} using trunk {sip_trunk_id}")
        
        # Create SIP participant for outbound call
        try:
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
            logger.error(f"Failed to create SIP participant: {e.message}")
            agent_handler.disposition = Disposition.CALL_FAILED
            # Generate outcome and return
            outcome = await agent_handler.generate_voice_outcome()
            logger.info(f"Voice outcome: {outcome.to_json()}")
            return
    elif phone_number and not sip_trunk_id:
        logger.warning(f"Phone number provided ({phone_number}) but no SIP trunk ID - skipping outbound call")
    elif not phone_number:
        logger.info("No phone number provided - agent will handle inbound calls only")

    session = AgentSession(
        llm = google.LLM(
            model="gemini-2.5-flash-lite",
            thinking_config={
                'include_thoughts': False,
                'thinking_budget': 0
            }
        ),

        stt = deepgram.STT(
            model="nova-3",
            language="multi",
            interim_results=True,
            punctuate=True,
            smart_format=True,
            endpointing_ms=200,
            vad_events=True,
        ),
    
        tts = cartesia.TTS(
            model='sonic-2',
            encoding = "pcm_s16le",
            # Additional speed optimizations
            sample_rate=16000,
            speed=1.0,      
            emotion=["Neutral"],    # Single emotion for faster processing
        ),
        vad=ctx.proc.userdata['vad'],  # Use prewarmed VAD instance
        turn_detection=EnglishModel(),
    )

    # Start the session
    agent_class = agent_handler.create_agent_class()
    await session.start(
        room=ctx.room,
        agent=agent_class(),
        room_options=room_io.RoomOptions(
            audio_input=room_io.AudioInputOptions()
        )
    )

    # For outbound calls, wait for user to speak first
    # For inbound calls, we would greet immediately
    
    # Session will handle the conversation automatically
    # The agent will use function tools to end the call when appropriate
    
    # Generate final outcome
    outcome = await agent_handler.generate_voice_outcome()
    logger.info(f"Voice outcome: {outcome.to_json()}")


if __name__ == "__main__":
    agents.cli.run_app(server)
