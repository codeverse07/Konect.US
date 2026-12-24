from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field


class ProfileOut(BaseModel):
    display_name: str
    bio: str
    avatar_url: str
    avatar_color: str
    cultural_background: str
    communication_style: str
    preferred_language: str
    pronouns: str
    timezone: str

    model_config = {"from_attributes": True}


class ProfileUpdate(BaseModel):
    display_name: Optional[str] = Field(None, min_length=1, max_length=120)
    bio: Optional[str] = Field(None, max_length=1000)
    avatar_url: Optional[str] = Field(None, max_length=512)
    avatar_color: Optional[str] = Field(None, max_length=32)
    cultural_background: Optional[str] = Field(None, max_length=200)
    communication_style: Optional[str] = Field(None, max_length=120)
    preferred_language: Optional[str] = Field(None, max_length=32)
    pronouns: Optional[str] = Field(None, max_length=48)
    timezone: Optional[str] = Field(None, max_length=64)
    onboarding_completed: Optional[bool] = None


class PreferencesOut(BaseModel):
    theme: str
    allow_ai_facilitation: bool
    ai_intervention_style: str
    allow_read_receipts: bool
    allow_typing_indicators: bool
    show_online_status: bool
    notify_invitations: bool
    notify_messages: bool
    notify_ai_insights: bool
    data_retention_days: int

    model_config = {"from_attributes": True}


class PreferencesUpdate(BaseModel):
    theme: Optional[str] = Field(None, pattern=r"^(dark|light)$")
    allow_ai_facilitation: Optional[bool] = None
    ai_intervention_style: Optional[str] = Field(None, pattern=r"^(minimal|balanced|proactive)$")
    allow_read_receipts: Optional[bool] = None
    allow_typing_indicators: Optional[bool] = None
    show_online_status: Optional[bool] = None
    notify_invitations: Optional[bool] = None
    notify_messages: Optional[bool] = None
    notify_ai_insights: Optional[bool] = None
    data_retention_days: Optional[int] = Field(None, ge=7, le=3650)


class ConsentUpdateRequest(BaseModel):
    scope: str = Field(
        ...,
        pattern=r"^(sanctuary_memory|bridge_ai|shared_insights|research_anonymized|personality_personalization|personality_behavioral_learning)$",
    )
    granted: bool
    context_ref: Optional[str] = None


class ConsentOut(BaseModel):
    id: str
    scope: str
    granted: bool
    version: str
    context_ref: Optional[str]
    created_at: datetime

    model_config = {"from_attributes": True}


class UserMeOut(BaseModel):
    id: str
    email: str
    username: str
    is_verified: bool
    is_admin: bool = False
    is_root_admin: bool = False
    onboarding_completed: bool
    created_at: datetime
    profile: ProfileOut
    preferences: PreferencesOut
    consents: List[ConsentOut] = []


class UserSummaryOut(BaseModel):
    id: str
    username: str
    display_name: str
    avatar_url: str
    avatar_color: str
    online: bool = False
