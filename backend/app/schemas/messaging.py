from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, field_validator
from app.schemas.types import UtcDatetime


class ReactionOut(BaseModel):
    id: str
    user_id: str
    emoji: str


class MessageOut(BaseModel):
    id: str
    conversation_id: str
    room_id: str
    sender_user_id: Optional[str]
    sender_name: str = ""
    sender_avatar_color: str = "#6366f1"
    sender_type: str
    content: str
    reply_to_id: Optional[str]
    delivery_status: str
    metadata_json: Dict[str, Any] = {}
    is_edited: bool
    is_deleted: bool
    reactions: List[ReactionOut] = []
    created_at: UtcDatetime
    updated_at: UtcDatetime


class MessageCreate(BaseModel):
    content: str = Field(..., min_length=1, max_length=6000)
    reply_to_id: Optional[str] = None
    async_ai: bool = False


class MessageEdit(BaseModel):
    content: str = Field(..., min_length=1, max_length=6000)


class ReactionToggle(BaseModel):
    emoji: str = Field(..., min_length=1, max_length=16)


class DirectRoomCreate(BaseModel):
    peer_user_id: str
    title: Optional[str] = Field(None, max_length=200)


class RoomAISettingUpdate(BaseModel):
    ai_enabled: bool


class RoomTitleUpdate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)

    @field_validator("title", mode="before")
    @classmethod
    def _strip_title(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()
        return value


class RoomSummaryOut(BaseModel):
    id: str
    room_type: str
    title: str
    conversation_id: str
    mode: str
    is_frozen_for_safety: bool
    is_terminated: bool = False
    ai_enabled: bool
    unread_count: int = 0
    last_message_preview: str = ""
    last_message_at: Optional[UtcDatetime] = None
    ai_pending: bool = False
    participants: List[Dict[str, Any]] = []


class SanctuarySessionCreate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    mode: str = Field(default="reflect", pattern=r"^(reflect|connect|understand|resolve)$")
    starter_prompt: Optional[str] = None
    initial_message: Optional[str] = Field(default=None, max_length=6000)
    async_ai: bool = True

    @field_validator("title", "initial_message", mode="before")
    @classmethod
    def _blank_to_none(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str):
            stripped = value.strip()
            return stripped if stripped else None
        return value


class CheckInCreate(BaseModel):
    mood_label: str = Field(..., min_length=1, max_length=64)
    intensity: int = Field(5, ge=1, le=10)
    energy_level: int = Field(5, ge=1, le=10)
    note: str = Field("", max_length=2000)
    tags: List[str] = []


class CheckInOut(BaseModel):
    id: str
    mood_label: str
    intensity: int
    energy_level: int
    note: str
    tags: List[str]
    created_at: UtcDatetime

    model_config = {"from_attributes": True}


class JournalCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    prompt_used: str = Field("", max_length=300)
    content: str = Field(..., min_length=1, max_length=10000)
    mood_tag: str = Field("", max_length=64)
    request_ai_reflection: bool = True


class JournalOut(BaseModel):
    id: str
    title: str
    prompt_used: str
    content: str
    mood_tag: str
    ai_reflection: str
    is_private: bool
    created_at: UtcDatetime
    updated_at: UtcDatetime

    model_config = {"from_attributes": True}


class PersonalInsightOut(BaseModel):
    id: str
    conversation_id: Optional[str]
    title: str
    summary: str
    themes: List[str]
    created_at: UtcDatetime

    model_config = {"from_attributes": True}
