"""
Tests for transcript and recording capture functionality
"""
import pytest
from unittest.mock import MagicMock, AsyncMock
from medmatch_voice_agent.models import VoiceTrigger, Context, Contact, Policy, Disposition
from medmatch_voice_agent.agent import MedMatchAgent, on_session_end


class TestTranscriptCapture:
    """Test transcript capture from session reports"""
    
    @pytest.fixture
    def mock_voice_trigger(self):
        """Create a mock voice trigger for testing"""
        return VoiceTrigger(
            event_type="VOICE_TRIGGER",
            correlation_id="test-transcript-001",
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
    
    def test_agent_initializes_with_empty_transcript(self, mock_voice_trigger):
        """Test that agent starts with empty transcript"""
        agent = MedMatchAgent(mock_voice_trigger)
        
        assert agent.transcript == "", "Transcript should start empty"
        assert agent.recording_url is None, "Recording URL should start as None"
        
        print("✅ Agent initializes with empty transcript and no recording URL")
    
    @pytest.mark.asyncio
    async def test_transcript_populated_in_outcome(self, mock_voice_trigger):
        """Test that transcript is included in voice outcome when populated"""
        agent = MedMatchAgent(mock_voice_trigger)
        
        # Simulate transcript being captured
        sample_transcript = """user: Hello, this is the office manager.
agent: Thank you. A referral request is waiting for your review via a secure link. Have you received the secure link we sent via fax?
user: Yes, I received it.
agent: Thank you. Are you able to review it today?
user: Yes, I can review it today."""
        
        agent.transcript = sample_transcript
        agent.disposition = Disposition.CONFIRM_RECEIPT_READY_TODAY
        agent.connected = True
        
        outcome = await agent.generate_voice_outcome()
        
        # Verify transcript hash is not empty
        assert outcome.audit.transcript_hash != "", "Transcript hash should not be empty"
        
        # Verify it's different from empty string hash
        import hashlib
        empty_hash = hashlib.sha256("".encode('utf-8')).hexdigest()
        assert outcome.audit.transcript_hash != empty_hash, "Transcript hash should not be hash of empty string"
        
        # Verify the hash matches the transcript
        expected_hash = hashlib.sha256(sample_transcript.encode('utf-8')).hexdigest()
        assert outcome.audit.transcript_hash == expected_hash, "Transcript hash should match actual transcript"
        
        print(f"✅ Transcript hash correctly generated: {outcome.audit.transcript_hash[:16]}...")
    
    @pytest.mark.asyncio
    async def test_recording_enabled_flag_when_url_present(self, mock_voice_trigger):
        """Test that recording_enabled flag is set when recording URL exists"""
        agent = MedMatchAgent(mock_voice_trigger)
        
        # Without recording URL
        outcome1 = await agent.generate_voice_outcome()
        assert outcome1.audit.recording_enabled is False, "recording_enabled should be False without URL"
        
        # With recording URL
        agent.recording_url = "https://storage.example.com/recordings/session-123.mp3"
        outcome2 = await agent.generate_voice_outcome()
        assert outcome2.audit.recording_enabled is True, "recording_enabled should be True with URL"
        
        print("✅ recording_enabled flag correctly reflects recording URL presence")
    
    @pytest.mark.asyncio
    async def test_on_session_end_extracts_transcript(self, mock_voice_trigger):
        """Test that on_session_end callback extracts transcript from session report"""
        agent = MedMatchAgent(mock_voice_trigger)
        
        # Mock JobContext with session report
        mock_ctx = MagicMock()
        
        # Create mock ChatMessage items (matching LiveKit's ChatMessage structure)
        mock_item1 = MagicMock()
        mock_item1.role = "user"
        mock_item1.content = ["Hello, I'm calling about a referral."]  # content is a list
        
        mock_item2 = MagicMock()
        mock_item2.role = "assistant"
        mock_item2.content = ["Thank you for calling. I can help you with that."]
        
        mock_item3 = MagicMock()
        mock_item3.role = "user"
        mock_item3.content = ["Great, I received the fax."]
        
        # Mock ChatContext with items property
        mock_chat_history = MagicMock()
        mock_chat_history.items = [mock_item1, mock_item2, mock_item3]
        
        # Mock session report with correct structure
        mock_report = MagicMock()
        mock_report.chat_history = mock_chat_history
        
        # Mock audio_recording_path as a Path object
        from pathlib import Path
        mock_report.audio_recording_path = Path("/tmp/recordings/session-123.mp3")
        
        mock_ctx.make_session_report.return_value = mock_report
        
        # Call on_session_end
        await on_session_end(mock_ctx, agent)
        
        # Verify transcript was populated
        assert agent.transcript != "", "Transcript should be populated"
        assert "Hello, I'm calling about a referral" in agent.transcript, "User message should be in transcript"
        assert "Thank you for calling" in agent.transcript, "Agent message should be in transcript"
        assert "user:" in agent.transcript, "Transcript should include role labels"
        assert "assistant:" in agent.transcript, "Transcript should include role labels"
        
        # Verify recording path was extracted
        assert agent.recording_url is not None, "Recording URL should be extracted"
        assert "session-123.mp3" in agent.recording_url, "Recording path should contain filename"
        
        print(f"✅ on_session_end correctly extracts transcript ({len(agent.transcript)} chars)")
        print(f"   Transcript preview: {agent.transcript[:100]}...")
        print(f"   Recording path: {agent.recording_url}")
    
    @pytest.mark.asyncio
    async def test_on_session_end_handles_missing_data_gracefully(self, mock_voice_trigger):
        """Test that on_session_end handles missing data without crashing"""
        agent = MedMatchAgent(mock_voice_trigger)
        
        # Mock JobContext with minimal session report
        mock_ctx = MagicMock()
        
        # Mock ChatContext with empty items
        mock_chat_history = MagicMock()
        mock_chat_history.items = []  # Empty history
        
        mock_report = MagicMock(spec=['chat_history'])  # Only has chat_history
        mock_report.chat_history = mock_chat_history
        
        mock_ctx.make_session_report.return_value = mock_report
        
        # Should not raise exception
        await on_session_end(mock_ctx, agent)
        
        # Transcript should be empty but not None
        assert agent.transcript == "", "Transcript should be empty string when no history"
        assert agent.recording_url is None, "Recording URL should remain None when not available"
        
        print("✅ on_session_end handles missing data gracefully")
    
    @pytest.mark.asyncio
    async def test_on_session_end_handles_exception_gracefully(self, mock_voice_trigger):
        """Test that on_session_end logs errors but doesn't crash"""
        agent = MedMatchAgent(mock_voice_trigger)
        
        # Mock JobContext that raises exception
        mock_ctx = MagicMock()
        mock_ctx.make_session_report.side_effect = Exception("Session report unavailable")
        
        # Should not raise exception
        await on_session_end(mock_ctx, agent)
        
        # Agent should still have default values
        assert agent.transcript == "", "Transcript should remain empty on error"
        assert agent.recording_url is None, "Recording URL should remain None on error"
        
        print("✅ on_session_end handles exceptions gracefully")


class TestTranscriptHash:
    """Test transcript hash generation"""
    
    def test_empty_transcript_hash(self):
        """Test hash of empty transcript"""
        from medmatch_voice_agent.agent import MedMatchAgent
        from medmatch_voice_agent.models import VoiceTrigger, Context, Contact, Policy
        
        voice_trigger = VoiceTrigger(
            event_type="VOICE_TRIGGER",
            correlation_id="test-hash-001",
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
                callback_number="+18005550000"
            ),
            policy=Policy(max_attempts=3, retry_interval_minutes=60, timebox_hours=48),
            attempt_number=1
        )
        
        agent = MedMatchAgent(voice_trigger)
        hash_result = agent.generate_transcript_hash("")
        
        import hashlib
        expected = hashlib.sha256("".encode('utf-8')).hexdigest()
        assert hash_result == expected, "Empty transcript hash should match expected"
        
        print(f"✅ Empty transcript hash: {hash_result[:16]}...")
    
    def test_non_empty_transcript_hash(self):
        """Test hash of actual transcript"""
        from medmatch_voice_agent.agent import MedMatchAgent
        from medmatch_voice_agent.models import VoiceTrigger, Context, Contact, Policy
        
        voice_trigger = VoiceTrigger(
            event_type="VOICE_TRIGGER",
            correlation_id="test-hash-002",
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
                callback_number="+18005550000"
            ),
            policy=Policy(max_attempts=3, retry_interval_minutes=60, timebox_hours=48),
            attempt_number=1
        )
        
        agent = MedMatchAgent(voice_trigger)
        transcript = "user: Hello\nagent: Hi there"
        hash_result = agent.generate_transcript_hash(transcript)
        
        import hashlib
        expected = hashlib.sha256(transcript.encode('utf-8')).hexdigest()
        assert hash_result == expected, "Transcript hash should match expected"
        assert len(hash_result) == 64, "SHA-256 hash should be 64 characters"
        
        print(f"✅ Transcript hash: {hash_result[:16]}...")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
