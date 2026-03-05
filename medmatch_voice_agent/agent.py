"""
MedMatch Voice Agent
Core agent implementation using LiveKit Agents framework
"""
import asyncio
import hashlib
import json
import logging
from datetime import datetime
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
    JobProcess,
    RunContext
)
from livekit.plugins import deepgram, cartesia, silero, google, openai
from livekit.plugins.turn_detector.english import EnglishModel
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

logger = logging.getLogger(__name__)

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
        
        # Track conversation for audit
        self.conversation_transcript =[]

        end_call_tool = EndCallTool(
            extra_description="Ends the call with a structured disposition code after the communication is finished. Use this to end the conversation AFTER confirming the final outcome with the user.",
            delete_room=True,
            end_instructions="Thank the user for their time and wish them a good day.",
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
        - When you detect escalation, inform user that i am escalating the call for human review, and say goodbye. Do not end the call silently.

        # HOW TO END THE CALL (CRITICAL):
        - When you determine the outcome, set the disposition using the set_disposition(disposition) tool, say good bye to user and end the call. End the call immediately after saying goodbye and do not wait for user response to say any goodbye.
        - Always use the set_disposition(disposition) tool to set the proper disposition before ending the call.
        """
        super().__init__(instructions=instructions, tools = end_call_tool.tools)

    async def on_enter(self) -> None:
        """Called when the agent is first activated."""
        logger.info("MedMatch activated")

        greeting_instructions = "Greet the user in english language by saying 'Hello from MedMatch!'"
        await self.session.generate_reply(instructions=greeting_instructions)


    @agents.function_tool(description="Use this tool before ending the call to set the disposition after the conversation")
    async def set_disposition(
        self,
        disposition: str,
        notes: Optional[str] = None,
    ):
        """Set a specific disposition"""
        try:
            disp_enum = Disposition(disposition)
            if disp_enum not in self.script_def.allowed_dispositions:
                # If LLM guesses a wrong disposition, reject it so it tries again
                return f"Error: {disposition} not allowed for script. Allowed: {[d.value for d in self.script_def.allowed_dispositions]}"
            
            self.disposition = disp_enum
            logger.info(f"Setting disposition: {disposition}, notes: {notes}")
            
            return f"System: Disposition '{disposition}' recorded successfully. You can end call now."
            
        except ValueError:
            return f"Error: Invalid disposition {disposition}"

    @agents.function_tool(description="Flags the call for human review. Use when PHI is requested, clinical questions asked, or conversation goes off-script.")
    async def escalate(self, reason: str, ctx: RunContext):
        """Escalate call to human review (No SIP transfer, just backend task generation)"""
        self.escalation_required = True
        self.disposition = Disposition.ESCALATION_REQUIRED
        
        logger.warning(f"Call escalated: {reason}. Disposition: {self.disposition}")

        # Instruct the agent to inform the user it is ending the call for human review
        await ctx.session.generate_reply(
            instructions="Inform the user politely that you will have a human team member review this and reach out, then say goodbye."
        )
        
        return f"Call escalated with disposition {self.disposition}. Now end the call using end call tool"

    @agents.function_tool(description="Call this tool if you detect a voicemail system, AFTER hearing the voicemail greeting beep.")
    async def detected_voicemail(self, ctx: RunContext):
        """Handle voicemail detection and leave message"""
        self.voicemail_left = True
        self.disposition = Disposition.VOICEMAIL_LEFT
        
        # We return a strict instruction to the LLM to read the exact template, then end the call
        voicemail_template = self.script_def.format_voicemail(self.context)
        
        return f"Please read the following voicemail message exactly as written: '{voicemail_template}'. Then immediately call the end call tool with disposition 'VOICEMAIL_LEFT'."
        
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

@server.rtc_session(agent_name="medmatch-voice-agent")
async def medmatch_agent(ctx: agents.JobContext):
    """Main entrypoint for the MedMatch voice agent"""
    logger.info("MedMatch Voice Agent starting...")
    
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
            logger.error(f"Failed to create SIP participant: {e.message}")
            agent_handler.disposition = Disposition.CALL_FAILED
            outcome = await agent_handler.generate_voice_outcome()
            logger.info(f"Voice outcome: {outcome.to_json()}")
            return
    elif phone_number and not sip_trunk_id:
        logger.warning(f"Phone number provided ({phone_number}) but no SIP trunk ID - skipping outbound call")
    elif not phone_number:
        logger.info("No phone number provided - agent will handle inbound calls only")

    session = AgentSession(
        llm=openai.realtime.RealtimeModel(
            model='gpt-realtime',
            modalities = ["audio"],
            voice="alloy",
            temperature=0.8,
            turn_detection=TurnDetection(
                type="semantic_vad",
                eagerness="medium",
                threshold=0.5,
                prefix_padding_ms=300,
                silence_duration_ms=500,
                create_response=True,
                interrupt_response=True,
        )
        ),
    )

    await session.start(
        room=ctx.room,
        agent=agent_handler,
        room_options=room_io.RoomOptions(
            audio_input=room_io.AudioInputOptions(sample_rate=16000)
        )
    )
    await ctx.connect()

    # Note: Agent will interact automatically. The tools dictate when and how the call ends.
    
    # Generate final outcome after call drops
    outcome = await agent_handler.generate_voice_outcome()
    logger.info(f"Voice outcome: {outcome.to_json()}")

if __name__ == "__main__":
    agents.cli.run_app(server)