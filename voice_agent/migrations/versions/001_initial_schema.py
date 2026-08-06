"""
Initial database schema

Revision ID: 001
Revises: 
Create Date: 2024-01-01 00:00:00.000000

"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = '001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create call_sessions table
    op.create_table(
        'call_sessions',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('voice_trigger_id', sa.String(255), unique=True, nullable=False),
        sa.Column('direction', sa.Enum('inbound', 'outbound', name='calldirection'), nullable=False),
        sa.Column('status', sa.Enum('initiated', 'ringing', 'connected', 'in_progress', 'completed', 'failed', 'no_answer', 'busy', 'voicemail', 'transferred', 'escalated', 'dnc_blocked', 'policy_blocked', 'postponed', name='callstatus'), nullable=True),
        sa.Column('disposition', sa.Enum('resolved', 'transferred_to_human', 'escalation_required', 'callback_scheduled', 'information_provided', 'voicemail_left', 'no_answer', 'call_failed', 'wrong_number', 'decline', 'no_response', 'dnc_requested', name='disposition'), nullable=True),
        sa.Column('phone_e164', sa.String(50), nullable=False, index=True),
        sa.Column('contact_name', sa.String(255), nullable=True),
        sa.Column('call_window_start', sa.String(5), nullable=True),
        sa.Column('call_window_end', sa.String(5), nullable=True),
        sa.Column('timezone', sa.String(50), default='UTC'),
        sa.Column('sip_trunk_id', sa.String(255), nullable=True),
        sa.Column('room_name', sa.String(255), nullable=True),
        sa.Column('max_attempts', sa.Integer, default=3),
        sa.Column('attempt_number', sa.Integer, default=1),
        sa.Column('retry_interval_minutes', sa.Integer, default=60),
        sa.Column('timebox_hours', sa.Integer, default=48),
        sa.Column('first_attempt_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_attempt_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('connected_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('duration_seconds', sa.Integer, nullable=True),
        sa.Column('was_connected', sa.Boolean, default=False),
        sa.Column('voicemail_left', sa.Boolean, default=False),
        sa.Column('was_transferred', sa.Boolean, default=False),
        sa.Column('escalation_required', sa.Boolean, default=False),
        sa.Column('transcript', sa.Text, nullable=True),
        sa.Column('transcript_hash', sa.String(64), nullable=True),
        sa.Column('recording_url', sa.String(1024), nullable=True),
        sa.Column('context', postgresql.JSON, default=dict),
        sa.Column('notes', sa.Text, nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    )
    
    # Create indexes for call_sessions
    op.create_index('idx_call_sessions_correlation', 'call_sessions', ['voice_trigger_id'])
    op.create_index('idx_call_sessions_phone_status', 'call_sessions', ['phone_e164', 'status'])
    op.create_index('idx_call_sessions_created_at', 'call_sessions', ['created_at'])
    op.create_index('idx_call_sessions_disposition', 'call_sessions', ['disposition'])
    
    # Create audit_logs table
    op.create_table(
        'audit_logs',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('call_session_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('call_sessions.id'), nullable=True),
        sa.Column('event_type', sa.String(100), nullable=False, index=True),
        sa.Column('voice_trigger_id', sa.String(255), nullable=True, index=True),
        sa.Column('details', postgresql.JSON, default=dict),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    )
    
    op.create_index('idx_audit_logs_event_type_created', 'audit_logs', ['event_type', 'created_at'])
    
    # Create dnc_list table
    op.create_table(
        'dnc_list',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('phone_e164', sa.String(50), unique=True, nullable=False, index=True),
        sa.Column('reason', sa.String(255), nullable=True),
        sa.Column('source', sa.String(100), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    )
    
    # Create knowledge_documents table
    op.create_table(
        'knowledge_documents',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('source', sa.String(1024), nullable=False),
        sa.Column('source_tag', sa.String(255), nullable=False, index=True),
        sa.Column('document_type', sa.Enum('pdf', 'txt', 'docx', 'markdown', name='documenttype'), nullable=False),
        sa.Column('content_hash', sa.String(64), nullable=True),
        sa.Column('title', sa.String(1024), nullable=True),
        sa.Column('document_metadata', postgresql.JSON, default=dict),
        sa.Column('vector_namespace', sa.String(255), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    )
    
    op.create_index('idx_knowledge_source_tag', 'knowledge_documents', ['source_tag'])
    op.create_index('idx_knowledge_content_hash', 'knowledge_documents', ['content_hash'])
    
    # Create knowledge_chunks table
    op.create_table(
        'knowledge_chunks',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('document_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('knowledge_documents.id'), nullable=False),
        sa.Column('content', sa.Text, nullable=False),
        sa.Column('chunk_index', sa.Integer, nullable=False),
        sa.Column('vector_id', sa.String(255), nullable=True),
        sa.Column('start_index', sa.Integer, nullable=True),
        sa.Column('end_index', sa.Integer, nullable=True),
    )
    
    op.create_unique_constraint('uq_document_chunk', 'knowledge_chunks', ['document_id', 'chunk_index'])
    
    # Create rag_queries table
    op.create_table(
        'rag_queries',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('call_session_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('call_sessions.id'), nullable=True),
        sa.Column('query', sa.Text, nullable=False),
        sa.Column('source_tag', sa.String(255), nullable=True),
        sa.Column('results_count', sa.Integer, default=0),
        sa.Column('top_score', sa.Float, nullable=True),
        sa.Column('results', postgresql.JSON, default=list),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    )
    
    op.create_index('idx_rag_queries_call_session', 'rag_queries', ['call_session_id'])
    
    # Create system_config table
    op.create_table(
        'system_config',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('key', sa.String(255), unique=True, nullable=False, index=True),
        sa.Column('value', sa.String(1024), nullable=True),
        sa.Column('value_json', postgresql.JSON, nullable=True),
        sa.Column('description', sa.Text, nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    # Drop tables in reverse order
    op.drop_table('system_config')
    op.drop_table('rag_queries')
    op.drop_table('knowledge_chunks')
    op.drop_table('knowledge_documents')
    op.drop_table('dnc_list')
    op.drop_table('audit_logs')
    op.drop_table('call_sessions')
    
    # Drop enum types
    op.execute("DROP TYPE IF EXISTS calldirection")
    op.execute("DROP TYPE IF EXISTS callstatus")
    op.execute("DROP TYPE IF EXISTS disposition")
    op.execute("DROP TYPE IF EXISTS documenttype")
