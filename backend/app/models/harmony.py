from datetime import datetime, timezone
import uuid

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
)

from app.core.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AIIntervention(Base):
    __tablename__ = "ai_interventions"

    id = Column(String(36), primary_key=True, default=_uuid)
    room_id = Column(String(36), ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False, index=True)
    conversation_id = Column(String(36), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=True, index=True)
    trigger_message_id = Column(String(36), ForeignKey("messages.id", ondelete="SET NULL"), nullable=True)
    output_message_id = Column(String(36), ForeignKey("messages.id", ondelete="SET NULL"), nullable=True)
    gate_route = Column(String(24), nullable=False)  # ALLOW | SUPPRESS | HOLD | REJECT | ESCALATE
    decision_type = Column(String(24), nullable=False)  # RESPOND | SUGGEST | WAIT | SILENCE | REQUEST_APPROVAL | ESCALATE
    reason = Column(Text, default="", nullable=False)
    possible_emotion = Column(String(64), default="", nullable=False)
    confidence = Column(Float, default=0.0, nullable=False)
    evidence = Column(Text, default="", nullable=False)
    alternative_interpretation = Column(String(128), default="", nullable=False)
    recommended_action = Column(String(128), default="", nullable=False)
    provider_used = Column(String(64), default="local_fallback", nullable=False)
    model_used = Column(String(128), default="", nullable=False)
    latency_ms = Column(Integer, default=0, nullable=False)
    token_count = Column(Integer, default=0, nullable=False)
    retry_count = Column(Integer, default=0, nullable=False)
    validation_passed = Column(Boolean, default=True, nullable=False)
    selected_agents = Column(JSON, default=list, nullable=False)
    trace_json = Column(JSON, default=dict, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False, index=True)


class AgentExecution(Base):
    __tablename__ = "agent_executions"

    id = Column(String(36), primary_key=True, default=_uuid)
    intervention_id = Column(String(36), ForeignKey("ai_interventions.id", ondelete="CASCADE"), nullable=False, index=True)
    agent_name = Column(String(64), nullable=False, index=True)
    stage = Column(String(64), nullable=False)
    status = Column(String(24), nullable=False)  # completed | failed | retried | skipped
    input_summary = Column(JSON, default=dict, nullable=False)
    output_json = Column(JSON, default=dict, nullable=False)
    confidence = Column(Float, default=0.0, nullable=False)
    duration_ms = Column(Integer, default=0, nullable=False)
    error_message = Column(Text, default="", nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)


class AgentMessage(Base):
    __tablename__ = "agent_messages"

    id = Column(String(36), primary_key=True, default=_uuid)
    intervention_id = Column(String(36), ForeignKey("ai_interventions.id", ondelete="CASCADE"), nullable=False, index=True)
    from_agent = Column(String(64), nullable=False)
    to_agent = Column(String(64), nullable=False)
    message_type = Column(String(32), nullable=False)  # handoff | finding | validation | conflict_resolution
    payload_json = Column(JSON, default=dict, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)


class Task(Base):
    __tablename__ = "tasks"

    id = Column(String(36), primary_key=True, default=_uuid)
    intervention_id = Column(String(36), ForeignKey("ai_interventions.id", ondelete="CASCADE"), nullable=False, index=True)
    assigned_agent = Column(String(64), nullable=False)
    objective = Column(Text, nullable=False)
    depends_on_task_id = Column(String(36), nullable=True)
    status = Column(String(24), default="completed", nullable=False)  # pending | running | completed | failed
    result_summary = Column(Text, default="", nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)


class SafetyReport(Base):
    __tablename__ = "safety_reports"

    id = Column(String(36), primary_key=True, default=_uuid)
    reporter_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    reported_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    room_id = Column(String(36), ForeignKey("rooms.id", ondelete="SET NULL"), nullable=True, index=True)
    bridge_session_id = Column(String(36), ForeignKey("bridge_sessions.id", ondelete="SET NULL"), nullable=True)
    category = Column(String(64), nullable=False)  # abuse | coercion | self_harm | harassment | privacy_concern | human_escalation
    severity = Column(String(24), default="medium", nullable=False)  # low | medium | high | critical
    description = Column(Text, nullable=False)
    status = Column(String(24), default="open", nullable=False)  # open | reviewing | resolved | escalated
    resolution_notes = Column(Text, default="", nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(String(36), primary_key=True, default=_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(48), nullable=False)  # invitation | message | bridge_update | safety | insight
    title = Column(String(200), nullable=False)
    body = Column(Text, nullable=False)
    link_url = Column(String(255), default="", nullable=False)
    is_read = Column(Boolean, default=False, nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False, index=True)


class Feedback(Base):
    __tablename__ = "feedback"

    id = Column(String(36), primary_key=True, default=_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    intervention_id = Column(String(36), ForeignKey("ai_interventions.id", ondelete="CASCADE"), nullable=False, index=True)
    helpful = Column(Boolean, nullable=False)
    corrected_emotion = Column(String(64), default="", nullable=False)
    correction_note = Column(Text, default="", nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(String(36), primary_key=True, default=_uuid)
    actor_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    action = Column(String(64), nullable=False, index=True)
    target_type = Column(String(64), nullable=False)
    target_id = Column(String(64), default="", nullable=False)
    outcome = Column(String(24), default="success", nullable=False)  # success | denied | escalated
    details = Column(JSON, default=dict, nullable=False)
    ip_address = Column(String(64), default="", nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False, index=True)
