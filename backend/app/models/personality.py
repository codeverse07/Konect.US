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
    UniqueConstraint,
)

from app.core.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PersonalityProfile(Base):
    """
    Long-term baseline personality preferences + declared communication preferences
    + inferred medium-term behavioural patterns (kept strictly separate).
    One isolated record per user; NEVER merged across users or shared without consent.
    """

    __tablename__ = "personality_profiles"

    id = Column(String(36), primary_key=True, default=_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    version = Column(Integer, default=1, nullable=False)

    # Level A — Baseline Personality (continuous 0..100 preference scores, non-clinical)
    dim_ei = Column(Float, default=50.0, nullable=False)  # 0 = Introverted/Reflective, 100 = Extraverted/Expressive
    dim_sn = Column(Float, default=50.0, nullable=False)  # 0 = Concrete/Practical, 100 = Intuitive/Conceptual
    dim_tf = Column(Float, default=50.0, nullable=False)  # 0 = Analytical/Task, 100 = Empathetic/Values
    dim_jp = Column(Float, default=50.0, nullable=False)  # 0 = Flexible/Exploratory, 100 = Structured/Decisive
    baseline_confidence = Column(Float, default=0.0, nullable=False)
    baseline_source = Column(String(32), default="unset", nullable=False)  # unset | assessment | explicit | gradual
    baseline_type_label = Column(String(16), default="", nullable=False)  # optional derived non-clinical 4-letter label
    assessment_completed_at = Column(DateTime(timezone=True), nullable=True)
    assessment_answers_json = Column(JSON, default=dict, nullable=False)  # strictly private!

    # Explicitly declared preferences & values (always take precedence over inferred patterns)
    declared_prefs_json = Column(JSON, default=dict, nullable=False)
    personal_values_json = Column(JSON, default=list, nullable=False)
    decision_tendencies_json = Column(JSON, default=dict, nullable=False)

    # Level B — Inferred medium-term behavioural patterns (strictly separated from declared prefs)
    # Structure per key: {"score": 0..100, "confidence": 0..1, "evidence_count": int, "locked_by_user": bool, "updated_at": iso}
    behavioral_scores_json = Column(JSON, default=dict, nullable=False)

    last_observation_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class BehaviourObservation(Base):
    """
    Evidence record derived from permitted interactions, feedback, assessments, or user overrides.
    References source_message_id instead of duplicating raw message bodies.
    Idempotent via UNIQUE(user_id, source_message_id, signal_key).
    """

    __tablename__ = "behaviour_observations"

    id = Column(String(36), primary_key=True, default=_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    room_id = Column(String(36), ForeignKey("rooms.id", ondelete="SET NULL"), nullable=True, index=True)
    conversation_id = Column(String(36), ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True)
    source_message_id = Column(String(36), ForeignKey("messages.id", ondelete="SET NULL"), nullable=True, index=True)
    source = Column(String(32), default="message", nullable=False)  # message | feedback | assessment | user_override
    signal_key = Column(String(64), nullable=False, index=True)
    evidence_value = Column(Float, nullable=False)  # 0..100
    confidence = Column(Float, default=0.5, nullable=False)  # 0..1
    alpha_applied = Column(Float, default=0.0, nullable=False)
    consent_snapshot = Column(Boolean, default=True, nullable=False)
    room_type = Column(String(24), default="sanctuary", nullable=False)
    note = Column(Text, default="", nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False, index=True)

    __table_args__ = (
        UniqueConstraint("user_id", "source_message_id", "signal_key", name="uq_behaviour_obs_idempotent"),
        Index("ix_behaviour_obs_user_created", "user_id", "created_at"),
    )


class ConversationState(Base):
    """
    Level C — Temporary, real-time situational state per (conversation_id, user_id).
    Never treated as a permanent personality trait. Decays naturally toward neutral.
    """

    __tablename__ = "conversation_states"

    id = Column(String(36), primary_key=True, default=_uuid)
    conversation_id = Column(String(36), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)

    current_intent = Column(String(120), default="communicate", nullable=False)
    expressed_emotion = Column(String(64), default="neutral", nullable=False)
    communication_tone = Column(String(64), default="neutral", nullable=False)
    current_topic = Column(String(200), default="", nullable=False)

    # 0..100 rolling short-term scores
    anger = Column(Float, default=10.0, nullable=False)
    frustration = Column(Float, default=15.0, nullable=False)
    confusion = Column(Float, default=15.0, nullable=False)
    emotional_intensity = Column(Float, default=20.0, nullable=False)
    defensiveness = Column(Float, default=15.0, nullable=False)
    escalation_risk = Column(Float, default=10.0, nullable=False)
    advice_readiness = Column(Float, default=55.0, nullable=False)

    needs_hint = Column(String(32), default="observe", nullable=False)  # clarification | support | practical | observe
    turn_count = Column(Integer, default=0, nullable=False)
    last_message_id = Column(String(36), nullable=True)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("conversation_id", "user_id", name="uq_conv_state_user"),
    )


class PersonalityScoreHistory(Base):
    """
    Immutable versioned audit trail of baseline and behavioural score updates with reason & alpha.
    """

    __tablename__ = "personality_score_history"

    id = Column(String(36), primary_key=True, default=_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    profile_version = Column(Integer, nullable=False)
    dimension_level = Column(String(24), nullable=False)  # baseline | behavioral
    dimension_key = Column(String(64), nullable=False, index=True)
    old_score = Column(Float, nullable=False)
    new_score = Column(Float, nullable=False)
    delta = Column(Float, nullable=False)
    alpha = Column(Float, default=0.0, nullable=False)
    source = Column(String(32), nullable=False)  # assessment | behavioral_learning | user_correction | feedback | reset
    reason = Column(Text, default="", nullable=False)
    observation_id = Column(String(36), ForeignKey("behaviour_observations.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False, index=True)

    __table_args__ = (
        Index("ix_personality_hist_user_ver", "user_id", "profile_version"),
    )
