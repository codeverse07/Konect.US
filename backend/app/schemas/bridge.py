from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field
from app.schemas.types import UtcDatetime


class BridgeCreateRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=200)
    topic: str = Field("", max_length=2000)
    mode: str = Field(default="understand", pattern=r"^(connect|understand|resolve)$")
    invitee_identifier: Optional[str] = Field(None, max_length=255)  # email, username, or blank for invite link
    invitation_message: str = Field("", max_length=1000)


class InvitationOut(BaseModel):
    id: str
    bridge_session_id: str
    bridge_title: str = ""
    bridge_mode: str = "understand"
    bridge_topic: str = ""
    inviter_id: str
    inviter_name: str = ""
    invitee_id: Optional[str]
    invitee_email: str
    invite_token: str = ""
    message: str
    status: str
    created_at: UtcDatetime
    responded_at: Optional[UtcDatetime] = None


class InvitationRespondRequest(BaseModel):
    action: str = Field(..., pattern=r"^(accept|decline)$")


class PrivatePerspectiveUpdate(BaseModel):
    raw_narrative: str = Field(..., min_length=5, max_length=8000)
    feelings_stated: str = Field("", max_length=2000)
    core_needs: str = Field("", max_length=2000)
    ask_ai_coach: bool = True


class PrivatePerspectiveOut(BaseModel):
    id: str
    bridge_session_id: str
    user_id: str
    raw_narrative: str
    feelings_stated: str
    core_needs: str
    private_notes: List[Dict[str, Any]]
    ai_identified_concerns: List[str]
    ai_neutral_reframe: str
    ai_confidence: float
    updated_at: UtcDatetime

    model_config = {"from_attributes": True}


class ConsentShareRequest(BaseModel):
    approved_summary: str = Field(..., min_length=5, max_length=4000)
    shared_needs: List[str] = []
    shared_boundaries: List[str] = []
    ready_for_shared_room: bool = True


class SharedApprovedInfoOut(BaseModel):
    id: str
    bridge_session_id: str
    owner_user_id: str
    owner_name: str = ""
    approved_summary: str
    shared_needs: List[str]
    shared_boundaries: List[str]
    consent_granted_at: UtcDatetime


class AgreementCreateRequest(BaseModel):
    text: str = Field(..., min_length=3, max_length=1000)


class AgreementConfirmRequest(BaseModel):
    status: str = Field(..., pattern=r"^(agreed|unresolved)$")


class AgreementOut(BaseModel):
    id: str
    bridge_session_id: str
    proposed_by_user_id: Optional[str]
    proposed_by_ai: bool
    text: str
    status: str
    creator_confirmed: bool
    partner_confirmed: bool
    created_at: UtcDatetime


class BridgeStatusAction(BaseModel):
    action: str = Field(..., pattern=r"^(pause|resume|conclude|terminate|mark_unresolved|leave)$")
    outcome_summary: str = Field("", max_length=2000)


class BridgeSessionOut(BaseModel):
    id: str
    room_id: str
    conversation_id: str
    creator_id: str
    creator_name: str = ""
    partner_id: Optional[str]
    partner_name: str = ""
    title: str
    topic: str
    mode: str
    status: str
    common_ground_summary: str
    common_ground_points: List[str]
    creator_ready: bool
    partner_ready: bool
    outcome_summary: str
    safety_frozen: bool
    invite_token: str = ""
    shared_items: List[SharedApprovedInfoOut] = []
    agreements: List[AgreementOut] = []
    created_at: UtcDatetime
    updated_at: UtcDatetime
