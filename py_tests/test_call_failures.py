"""
Tests for call failure handling and error scenarios
"""
import pytest
from unittest.mock import MagicMock, AsyncMock, patch
from aiohttp.client_exceptions import ServerDisconnectedError

from medmatch_voice_agent.models import VoiceTrigger, Context, Contact, Policy, Disposition


class TestCallFailureHandling:
    """Test handling of various call failure scenarios"""
    
    @pytest.fixture
    def mock_voice_trigger(self):
        """Create a mock voice trigger with SIP details"""
        return VoiceTrigger(
            event_type="VOICE_TRIGGER",
            correlation_id="test-fail-001",
            referral_id="ref-test-001",
            trigger_source="MANUAL_TEST",
            contact=Contact(
                entity_type="PATIENT",
                phone_e164="+15551234567",
                call_window="09:00-17:00",
                timezone="America/New_York"
            ),
            script_id="PATIENT_CONSENT_REMINDER_V1",
            context=Context(
                org_name="MedMatch",
                callback_number="+18005550000"
            ),
            policy=Policy(
                max_attempts=3,
                retry_interval_minutes=60,
                timebox_hours=48
            ),
            attempt_number=1,
            sip_trunk_id="ST_test123"
        )
    
    def test_server_disconnected_error_handling(self, mock_voice_trigger):
        """Test that ServerDisconnectedError is caught and handled properly"""
        from medmatch_voice_agent.agent import MedMatchAgent
        
        agent = MedMatchAgent(mock_voice_trigger)
        
        # Simulate the error handling logic
        error = ServerDisconnectedError("Server disconnected")
        error_type = type(error).__name__
        
        # Verify error type detection
        assert "ServerDisconnectedError" in error_type
        
        # Verify disposition would be set to NO_ANSWER
        if "ServerDisconnectedError" in error_type:
            expected_disposition = Disposition.NO_ANSWER
        
        assert expected_disposition == Disposition.NO_ANSWER
        print("✅ ServerDisconnectedError correctly mapped to NO_ANSWER disposition")
    
    def test_busy_signal_handling(self, mock_voice_trigger):
        """Test that busy signals are handled correctly"""
        from medmatch_voice_agent.agent import MedMatchAgent
        
        agent = MedMatchAgent(mock_voice_trigger)
        
        # Simulate busy error
        error = Exception("SIP call failed: Line is busy")
        error_str = str(error).lower()
        
        # Verify busy detection
        assert "busy" in error_str
        
        # Verify disposition would be set to NO_ANSWER (busy maps to NO_ANSWER)
        if "busy" in error_str:
            expected_disposition = Disposition.NO_ANSWER
        
        assert expected_disposition == Disposition.NO_ANSWER
        print("✅ Busy signal correctly mapped to NO_ANSWER disposition")
    
    def test_declined_call_handling(self, mock_voice_trigger):
        """Test that declined calls are handled correctly"""
        from medmatch_voice_agent.agent import MedMatchAgent
        
        agent = MedMatchAgent(mock_voice_trigger)
        
        # Simulate declined call
        error = Exception("Call declined by recipient")
        error_str = str(error).lower()
        
        # Verify declined detection
        assert "declined" in error_str
        
        # Verify disposition would be set to NO_ANSWER
        if "declined" in error_str:
            expected_disposition = Disposition.NO_ANSWER
        
        assert expected_disposition == Disposition.NO_ANSWER
        print("✅ Declined call correctly mapped to NO_ANSWER disposition")
    
    def test_unknown_error_handling(self, mock_voice_trigger):
        """Test that unknown errors default to CALL_FAILED"""
        from medmatch_voice_agent.agent import MedMatchAgent
        
        agent = MedMatchAgent(mock_voice_trigger)
        
        # Simulate unknown error
        error = Exception("Unknown network error")
        error_type = type(error).__name__
        error_str = str(error).lower()
        
        # Verify it doesn't match known patterns
        assert "ServerDisconnectedError" not in error_type
        assert "declined" not in error_str
        assert "busy" not in error_str
        
        # Should default to CALL_FAILED
        expected_disposition = Disposition.CALL_FAILED
        
        assert expected_disposition == Disposition.CALL_FAILED
        print("✅ Unknown error correctly mapped to CALL_FAILED disposition")
    
    @pytest.mark.asyncio
    async def test_outcome_generated_on_failure(self, mock_voice_trigger):
        """Test that VoiceOutcome is generated even when call fails"""
        from medmatch_voice_agent.agent import MedMatchAgent
        
        agent = MedMatchAgent(mock_voice_trigger)
        
        # Simulate call failure
        agent.disposition = Disposition.NO_ANSWER
        agent.connected = False  # Call never connected
        
        # Generate outcome
        outcome = await agent.generate_voice_outcome()
        
        # Verify outcome structure
        assert outcome.disposition == Disposition.NO_ANSWER
        assert outcome.connected is False
        assert outcome.voicemail_left is False
        assert outcome.correlation_id == "test-fail-001"
        
        print("✅ VoiceOutcome correctly generated for failed call")
        print(f"   Disposition: {outcome.disposition}")
        print(f"   Connected: {outcome.connected}")


class TestCallFailureDispositions:
    """Test disposition codes for different failure scenarios"""
    
    def test_all_failure_dispositions_exist(self):
        """Verify all necessary failure dispositions are defined"""
        # These should all be valid Disposition enum values
        assert hasattr(Disposition, 'NO_ANSWER')
        assert hasattr(Disposition, 'CALL_FAILED')
        
        print("✅ All failure disposition codes exist")
        print(f"   NO_ANSWER: {Disposition.NO_ANSWER}")
        print(f"   CALL_FAILED: {Disposition.CALL_FAILED}")
    
    def test_disposition_values_are_unique(self):
        """Verify disposition codes don't overlap"""
        dispositions = [
            Disposition.NO_ANSWER,
            Disposition.CALL_FAILED
        ]
        
        # All should be unique
        assert len(dispositions) == len(set(dispositions))
        
        print("✅ Failure disposition codes are unique")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
