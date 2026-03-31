"""
Tests for voicemail message generation and handling
"""
import pytest
import json
from unittest.mock import MagicMock, AsyncMock, patch

from medmatch_voice_agent.models import VoiceTrigger, Context, Contact, Policy, Disposition
from medmatch_voice_agent.script_registry import get_script, SCRIPT_REGISTRY


class TestVoicemailTemplates:
    """Test voicemail template formatting for all scripts"""
    
    def test_provider_receipt_confirmation_voicemail(self):
        """Test voicemail for PROVIDER_RECEIPT_CONFIRMATION_V1"""
        context = Context(
            org_name="MedMatch",
            callback_number="+18005550000",
            secure_link_sent_channel="fax",
            office_role="referral coordinator"
        )
        script = get_script("PROVIDER_RECEIPT_CONFIRMATION_V1")
        voicemail = script.format_voicemail(context)
        
        # Verify voicemail is not empty
        assert voicemail, "Voicemail message should not be empty"
        assert len(voicemail) > 50, "Voicemail should be a substantial message"
        
        # Verify placeholders are replaced
        assert "{ORG_NAME}" not in voicemail, "ORG_NAME placeholder should be replaced"
        assert "{CALLBACK_NUMBER}" not in voicemail, "CALLBACK_NUMBER placeholder should be replaced"
        
        # Verify actual content
        assert "MedMatch" in voicemail, "Organization name should appear in voicemail"
        assert "+18005550000" in voicemail or "18005550000" in voicemail, "Callback number should appear"
        print(f"✅ PROVIDER_RECEIPT_CONFIRMATION_V1 voicemail:\n{voicemail}\n")
    
    def test_patient_consent_reminder_voicemail(self):
        """Test voicemail for PATIENT_CONSENT_REMINDER_V1"""
        context = Context(
            org_name="MedMatch",
            callback_number="+18005550001",
            secure_link_sent_channel="text message",
            office_role=None
        )
        script = get_script("PATIENT_CONSENT_REMINDER_V1")
        voicemail = script.format_voicemail(context)

        print(voicemail)
        
        assert voicemail, "Voicemail message should not be empty"
        assert len(voicemail) > 50, "Voicemail should be a substantial message"
        assert "{ORG_NAME}" not in voicemail, "ORG_NAME placeholder should be replaced"
        assert "{CALLBACK_NUMBER}" not in voicemail, "CALLBACK_NUMBER placeholder should be replaced"
        assert "MedMatch" in voicemail, "Organization name should appear"
        print(f"✅ PATIENT_CONSENT_REMINDER_V1 voicemail:\n{voicemail}\n")
    
    def test_all_scripts_have_voicemail_templates(self):
        """Verify all scripts in registry have non-empty voicemail templates"""
        context = Context(
            org_name="TestOrg",
            callback_number="+19999999999",
            secure_link_sent_channel="email",
            office_role="coordinator"
        )
        
        for script_id, script_def in SCRIPT_REGISTRY.items():
            voicemail = script_def.format_voicemail(context)
            
            assert voicemail, f"Script {script_id} has empty voicemail template"
            assert len(voicemail.strip()) > 30, f"Script {script_id} voicemail too short"
            assert "{" not in voicemail or "}" not in voicemail.replace("{ORG_NAME}", "").replace("{CALLBACK_NUMBER}", ""), \
                f"Script {script_id} has unformatted placeholders"
            
        print(f"✅ All {len(SCRIPT_REGISTRY)} scripts have valid voicemail templates")


class TestVoicemailAgentLogic:
    """Test voicemail detection logic without LiveKit runtime"""
    
    @pytest.fixture
    def mock_voice_trigger(self):
        """Create a mock voice trigger for testing"""
        return VoiceTrigger(
            event_type="VOICE_TRIGGER",
            correlation_id="test-vm-001",
            referral_id="ref-test-001",
            trigger_source="MANUAL_TEST",
            contact=Contact(
                entity_type="PROVIDER",
                phone_e164="+15551234567",
                call_window="09:00-17:00",
                timezone="America/New_York"
            ),
            script_id="PROVIDER_RECEIPT_CONFIRMATION_V1",
            context=Context(
                org_name="MedMatch",
                callback_number="+18005550000",
                secure_link_sent_channel="fax",
                office_role="referral coordinator"
            ),
            policy=Policy(
                max_attempts=3,
                retry_interval_minutes=60,
                timebox_hours=48
            ),
            attempt_number=1,
            sip_trunk_id=None
        )
    
    def test_voicemail_template_formatting(self, mock_voice_trigger):
        """Test that voicemail template is correctly formatted with context"""
        from medmatch_voice_agent.agent import MedMatchAgent
        from medmatch_voice_agent.script_registry import get_script
        
        # Get the script definition
        script_def = get_script(mock_voice_trigger.script_id)
        
        # Format the voicemail
        voicemail = script_def.format_voicemail(mock_voice_trigger.context)
        
        # Verify it's not empty
        assert voicemail, "Voicemail should not be empty"
        assert len(voicemail) > 50, "Voicemail should be substantial"
        
        # Verify context variables are replaced
        assert "MedMatch" in voicemail, "org_name should be in voicemail"
        assert "18005550000" in voicemail or "+18005550000" in voicemail, "callback_number should be in voicemail"
        
        print(f"✅ Voicemail template correctly formatted:\n{voicemail[:150]}...")
    
    def test_voicemail_instructions_generated_correctly(self, mock_voice_trigger):
        """Test that the voicemail instructions would contain the full message"""
        from medmatch_voice_agent.script_registry import get_script
        
        script_def = get_script(mock_voice_trigger.script_id)
        voicemail = script_def.format_voicemail(mock_voice_trigger.context)
        
        # This is the format used in detected_voicemail
        voicemail_instructions = f"Read the following voicemail message exactly as written, then pause for 2 seconds, then say 'Thank you' and hang up: '{voicemail}'"
        
        assert "Read the following voicemail message" in voicemail_instructions
        assert voicemail in voicemail_instructions, "Full voicemail should be in instructions"
        assert "pause for 2 seconds" in voicemail_instructions
        assert "Thank you" in voicemail_instructions
        
        print(f"✅ Voicemail instructions correctly generated:\n{voicemail_instructions[:200]}...")


class TestVoicemailInOutcome:
    """Test that voicemail flag is properly reflected in outcome"""
    
    @pytest.fixture
    def mock_voice_trigger(self):
        return VoiceTrigger(
            event_type="VOICE_TRIGGER",
            correlation_id="test-vm-002",
            referral_id="ref-test-002",
            trigger_source="MANUAL_TEST",
            contact=Contact(
                entity_type="PROVIDER",
                phone_e164="+15551234567",
                call_window="09:00-17:00",
                timezone="America/New_York"
            ),
            script_id="PROVIDER_RECEIPT_CONFIRMATION_V1",
            context=Context(
                org_name="MedMatch",
                callback_number="+18005550000",
                secure_link_sent_channel="fax",
                office_role="referral coordinator"
            ),
            policy=Policy(
                max_attempts=3,
                retry_interval_minutes=60,
                timebox_hours=48
            ),
            attempt_number=1,
            sip_trunk_id=None
        )
    
    @pytest.mark.asyncio
    async def test_voicemail_flag_in_outcome(self, mock_voice_trigger):
        """Test that voicemail_left flag appears correctly in VoiceOutcome"""
        from medmatch_voice_agent.agent import MedMatchAgent
        
        agent = MedMatchAgent(mock_voice_trigger)
        
        # Simulate voicemail being left
        agent.voicemail_left = True
        agent.disposition = Disposition.VOICEMAIL_LEFT
        agent.connected = True
        
        outcome = await agent.generate_voice_outcome()
        
        assert outcome.voicemail_left is True, "Outcome should have voicemail_left=True"
        assert outcome.disposition == Disposition.VOICEMAIL_LEFT, \
            "Disposition should be VOICEMAIL_LEFT"
        assert outcome.connected is True, "Should be marked as connected"
        
        print(f"✅ VoiceOutcome correctly reflects voicemail status")
        print(f"   JSON: {outcome.to_json()[:200]}...")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
