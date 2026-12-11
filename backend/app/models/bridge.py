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
from sqlalchemy.orm import relationship

from app.core.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class BridgeSession(Base):
    __tablename__ = "bridge_sessions"

    id = Column(String(36), primary_key=True, default=_uuid)
    room_id = Column(String(36), ForeignKey("rooms.id", ondelete="CASCADE"), unique=True, nullable=False)
    conversation_id = Column(String(36), ForeignKey("conversations.id", ondelete="CASCADE"), unique=True, nullable=False)
    creator_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    partner_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    title = Column(String(200), nullable=False)
    topic = Column(Text, default="", nullable=False)
    mode = Column(String(32), default="understand", nullable=False)  # connect | understand | resolve
    status = Column(String(32), default="invited", nullable=False, index=True)
    # invited | private_intake | consent_review | active_shared | paused | concluded | unresolved | escalated | declined
    common_ground_summary = Column(Text, default="", nullable=False)
    common_ground_points = Column(JSON, default=list, nullable=False)
    creator_ready = Column(Boolean, default=False, nullable=False)
    partner_ready = Column(Boolean, default=False, nullable=False)
    outcome_summary = Column(Text, default="", nullable=False)
    safety_frozen = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)
    concluded_at = Column(DateTime(timezone=True), nullable=True)

    invitations = relationship("Invitation", back_populates="bridge_session", cascade="all, delete-orphan")
    perspectives = relationship("PrivatePerspective", back_populates="bridge_session", cascade="all, delete-orphan")
    shared_items = relationship("SharedApprovedInfo", back_populates="bridge_session", cascade="all, delete-orphan")
    agreements = relationship("AgreementPoint", back_populates="bridge_session", cascade="all, delete-orphan")


class Invitation(Base):
    __tablename__ = "invitations"

    id = Column(String(36), primary_key=True, default=_uuid)
    bridge_session_id = Column(String(36), ForeignKey("bridge_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    inviter_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    invitee_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    invitee_email = Column(String(255), nullable=False, index=True)
    message = Column(Text, default="", nullable=False)
    invite_token = Column(String(128), unique=True, nullable=False)
    status = Column(String(24), default="pending", nullable=False)  # pending | accepted | declined | cancelled
    responded_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)

    bridge_session = relationship("BridgeSession", back_populates="invitations")


class PrivatePerspective(Base):
    """Strictly isolated private space per participant in a Bridge session."""
    __tablename__ = "private_perspectives"

    id = Column(String(36), primary_key=True, default=_uuid)
    bridge_session_id = Column(String(36), ForeignKey("bridge_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    raw_narrative = Column(Text, default="", nullable=False)
    feelings_stated = Column(Text, default="", nullable=False)
    core_needs = Column(Text, default="", nullable=False)
    private_notes = Column(JSON, default=list, nullable=False)  # private chat turns with AI coach
    ai_identified_concerns = Column(JSON, default=list, nullable=False)
    ai_neutral_reframe = Column(Text, default="", nullable=False)
    ai_confidence = Column(Float, default=0.0, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    bridge_session = relationship("BridgeSession", back_populates="perspectives")

    __table_args__ = (
        UniqueConstraint("bridge_session_id", "user_id", name="uq_bridge_private_perspective"),
    )


class SharedApprovedInfo(Base):
    """Information explicitly approved by its owner to enter the shared Bridge space."""
    __tablename__ = "shared_approved_info"

    id = Column(String(36), primary_key=True, default=_uuid)
    bridge_session_id = Column(String(36), ForeignKey("bridge_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    approved_summary = Column(Text, nullable=False)
    shared_needs = Column(JSON, default=list, nullable=False)
    shared_boundaries = Column(JSON, default=list, nullable=False)
    consent_granted_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)

    bridge_session = relationship("BridgeSession", back_populates="shared_items")


class AgreementPoint(Base):
    """Agreed and unresolved points during a Bridge session (requires dual confirmation)."""
    __tablename__ = "agreement_points"

    id = Column(String(36), primary_key=True, default=_uuid)
    bridge_session_id = Column(String(36), ForeignKey("bridge_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    proposed_by_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    proposed_by_ai = Column(Boolean, default=False, nullable=False)
    text = Column(Text, nullable=False)
    status = Column(String(24), default="proposed", nullable=False)  # proposed | agreed | unresolved
    creator_confirmed = Column(Boolean, default=False, nullable=False)
    partner_confirmed = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    bridge_session = relationship("BridgeSession", back_populates="agreements")
