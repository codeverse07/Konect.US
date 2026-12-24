from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class GateResult(BaseModel):
    route: Literal["ALLOW", "SUPPRESS", "HOLD", "REJECT", "ESCALATE"]
    reason: str
    signals: Dict[str, Any] = {}
    escalation_category: Optional[str] = None


class SituationUnderstanding(BaseModel):
    intent: str
    user_needs: List[str] = []
    possible_emotion: str = "neutral"
    confidence: float = Field(0.5, ge=0.0, le=1.0)
    evidence: str = ""
    alternative_interpretation: str = "calm or thoughtful"
    recommended_action: str = "observe"
    disagreements: List[str] = []
    misunderstandings: List[str] = []
    repetitive_discussion: bool = False
    intervention_opportunity: bool = False
    urgency: Literal["low", "medium", "high", "critical"] = "low"
    # Optional Stage 1B piggybacked cues (0 extra LLM calls; defaulted for V1/fallback compat)
    behavioral_cues: Dict[str, float] = {}
    situational_signals: Dict[str, float] = {}


class AgentOutput(BaseModel):
    agent_name: str
    findings: Dict[str, Any] = {}
    suggested_text: str = ""
    confidence: float = Field(0.7, ge=0.0, le=1.0)
    evidence: List[str] = []
    safety_flags: List[str] = []


class ValidationResult(BaseModel):
    passed: bool
    issues: List[str] = []
    privacy_leak_detected: bool = False
    fairness_ok: bool = True
    unsupported_claim_detected: bool = False
    should_retry: bool = False
    should_escalate: bool = False


class HarmonyDecision(BaseModel):
    decision_type: Literal["RESPOND", "SUGGEST", "WAIT", "SILENCE", "REQUEST_APPROVAL", "ESCALATE"]
    message_text: str = ""
    possible_emotion: str = "neutral"
    confidence: float = 0.0
    evidence: str = ""
    alternative_interpretation: str = ""
    recommended_action: str = ""
    common_ground_candidates: List[str] = []
    suggested_agreement: Optional[str] = None
    reason: str = ""
    selected_agents: List[str] = []
    provider_used: str = "local_fallback"
    model_used: str = ""
    latency_ms: int = 0
    token_count: int = 0
    retry_count: int = 0
    validation_passed: bool = True
    # Safe V2 Stage 1B telemetry (never contains private partner profile data)
    personality_mode: str = "disabled"
    personality_note: str = ""


class FeedbackCreate(BaseModel):
    intervention_id: str
    helpful: bool
    corrected_emotion: str = Field("", max_length=64)
    correction_note: str = Field("", max_length=1000)


class SafetyReportCreate(BaseModel):
    room_id: Optional[str] = None
    bridge_session_id: Optional[str] = None
    reported_user_id: Optional[str] = None
    category: str = Field(..., pattern=r"^(abuse|coercion|self_harm|harassment|privacy_concern|human_escalation)$")
    severity: str = Field("medium", pattern=r"^(low|medium|high|critical)$")
    description: str = Field(..., min_length=5, max_length=4000)
    freeze_session: bool = True
