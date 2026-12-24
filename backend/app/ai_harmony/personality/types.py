from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field

# Canonical behavioural dimension keys (Level B — medium-term, 0..100)
BEHAVIORAL_KEYS: tuple[str, ...] = (
    # Communication preferences
    "conciseness",               # 0 = detailed, 100 = concise
    "directness",                # 0 = diplomatic, 100 = direct
    "concrete_vs_abstract",      # 0 = abstract concepts, 100 = practical examples
    "structure_preference",      # 0 = flexible/open, 100 = structured/step-by-step
    "disagreement_comfort",      # 0 = avoids friction, 100 = comfortable debating
    "suggestion_receptiveness",  # 0 = prefers venting/autonomy, 100 = welcomes suggestions
    # DOCX medium-term traits
    "conflict_handling",         # 0 = avoidant/de-escalating, 100 = active/addressing
    "assertiveness",             # 0 = deferential, 100 = assertive
    "empathy_expression",        # 0 = task-focused, 100 = strongly empathetic
    "openness_to_alternatives",  # 0 = firm/anchored, 100 = open to reframing
    "impulsiveness",             # 0 = deliberate/measured, 100 = reactive/quick
    "emotional_expression",      # 0 = reserved, 100 = emotionally expressive
    "decision_confidence",       # 0 = uncertain/exploring, 100 = decisive
    "reassurance_seeking",       # 0 = self-directed, 100 = seeks reassurance
)

BASELINE_DIMENSION_KEYS: tuple[str, ...] = ("dim_ei", "dim_sn", "dim_tf", "dim_jp")

BEHAVIORAL_LABELS: Dict[str, Dict[str, str]] = {
    "conciseness": {"low": "Detailed", "high": "Concise"},
    "directness": {"low": "Diplomatic", "high": "Direct"},
    "concrete_vs_abstract": {"low": "Abstract / Big-picture", "high": "Concrete / Examples"},
    "structure_preference": {"low": "Flexible / Exploratory", "high": "Structured / Step-by-step"},
    "disagreement_comfort": {"low": "Harmony-first", "high": "Direct debate OK"},
    "suggestion_receptiveness": {"low": "Autonomy / Be heard first", "high": "Welcomes suggestions"},
    "conflict_handling": {"low": "De-escalating / Gentle", "high": "Active resolution"},
    "assertiveness": {"low": "Soft-spoken", "high": "Assertive"},
    "empathy_expression": {"low": "Analytical / Task-first", "high": "Warm / Empathy-first"},
    "openness_to_alternatives": {"low": "Anchored", "high": "Open to alternatives"},
    "impulsiveness": {"low": "Deliberate / Reflective", "high": "Quick / Spontaneous"},
    "emotional_expression": {"low": "Reserved", "high": "Expressive"},
    "decision_confidence": {"low": "Exploring options", "high": "Decisive"},
    "reassurance_seeking": {"low": "Self-directed", "high": "Seeks reassurance"},
}

ALL_16_TYPE_LABELS: set[str] = {
    f"{ei}{sn}{tf}{jp}"
    for ei in ("I", "E")
    for sn in ("S", "N")
    for tf in ("T", "F")
    for jp in ("P", "J")
}

NON_CLINICAL_DISCLAIMER = (
    "These dimensions represent non-clinical communication preferences, not a medical diagnosis, "
    "scientific certainty, or permanent label. You can edit, override, disable, or reset them at any time."
)


class EvidenceSignal(BaseModel):
    signal_key: str
    evidence_value: float = Field(..., ge=0.0, le=100.0)
    confidence: float = Field(0.5, ge=0.0, le=1.0)
    source: Literal["message", "feedback", "assessment", "user_override"] = "message"
    note: str = ""
    dimension_level: Literal["baseline", "behavioral"] = "behavioral"


class SituationalSnapshot(BaseModel):
    current_intent: str = "communicate"
    expressed_emotion: str = "neutral"
    communication_tone: str = "neutral"
    current_topic: str = ""
    anger: float = Field(10.0, ge=0.0, le=100.0)
    frustration: float = Field(15.0, ge=0.0, le=100.0)
    confusion: float = Field(15.0, ge=0.0, le=100.0)
    emotional_intensity: float = Field(20.0, ge=0.0, le=100.0)
    defensiveness: float = Field(15.0, ge=0.0, le=100.0)
    escalation_risk: float = Field(10.0, ge=0.0, le=100.0)
    advice_readiness: float = Field(55.0, ge=0.0, le=100.0)
    needs_hint: Literal["clarification", "support", "practical", "observe"] = "observe"


class AdaptiveResponsePolicy(BaseModel):
    """
    Sanitized, non-leaking strategy directives injected into CommunicationAgent's system prompt
    and consulted by PlanningAgent. NEVER contains raw 4-letter type labels, assessment answers,
    raw user message copies, or partner's private traits.
    """

    enabled: bool = False
    mode: Literal["disabled", "observation_only", "personalized", "adaptive"] = "disabled"
    inactive_reason: str = ""  # flag_disabled | observation_only_flag | consent_missing | exception_fallback | ""
    tone: str = "natural, warm, respectful"
    energy_level: Literal["calm", "balanced", "expressive"] = "balanced"
    explanation_depth: Literal["concise", "balanced", "detailed"] = "balanced"
    structure: Literal["conversational", "structured_bullets", "single_focus", "open_reflective"] = "conversational"
    reasoning_style: Literal["balanced", "practical_examples", "conceptual"] = "balanced"
    ask_clarification: bool = False
    check_understanding: bool = False
    offer_suggestion: bool = True
    suggestion_count_hint: Literal["none", "single", "multiple"] = "balanced"  # type: ignore[assignment]
    reframe_style: str = "neutral_balanced"
    mediation_strategy: str = "acknowledge_both_neutrally"
    intervention_bias: Literal["hold_back", "neutral", "gentle_invite"] = "neutral"
    directive_summary: str = ""
    user_facing_note: str = ""  # Safe summary for "Why Harmony spoke" UI (zero private leak)
    applied_to_prompt: bool = False
    applied_to_intervention: bool = False
    fallback_used: bool = False
    error_code: str = ""
    signals_count: int = 0
    situational: Optional[SituationalSnapshot] = None

    def to_prompt_block(self) -> str:
        if not self.applied_to_prompt:
            return ""
        length_rule = (
            "1-2 crisp sentences"
            if self.explanation_depth == "concise"
            else ("a thorough, well-organized reply (can exceed 4 sentences)" if self.explanation_depth == "detailed"
                  else "2-4 natural sentences (expand slightly if using a list)")
        )
        sug_rule = (
            "none (listen/validate without pushing advice)"
            if not self.offer_suggestion
            else ("offer ONE clear, focused idea only" if self.suggestion_count_hint == "single"
                  else ("offer 2-4 practical concrete options" if self.suggestion_count_hint == "multiple"
                        else "offer a helpful suggestion if relevant"))
        )
        lines = [
            f"- TONE: {self.tone}",
            f"- ENERGY: {self.energy_level}",
            f"- LENGTH_AND_DEPTH: {self.explanation_depth} ({length_rule})",
            f"- STRUCTURE: {self.structure}",
            f"- REASONING_STYLE: {self.reasoning_style}",
            f"- SUGGESTIONS: {sug_rule}",
            f"- ASK_FOLLOWUP_QUESTION: {'yes (one natural question)' if self.ask_clarification else 'no (do not force a trailing question)'}",
            f"- CHECK_UNDERSTANDING: {'yes (briefly check if unclear)' if self.check_understanding else 'no (do NOT ask if you understood them correctly)'}",
            f"- MEDIATION_STRATEGY: {self.mediation_strategy}",
            "- PRIVACY_RULE: Never mention personality types, scores, assessments, or inferred traits.",
        ]
        if self.directive_summary:
            lines.append(f"- GUIDANCE: {self.directive_summary}")
        return "\n".join(lines)

    def to_safe_summary(self) -> Dict[str, Any]:
        return {
            "tone": self.tone,
            "energy_level": self.energy_level,
            "explanation_depth": self.explanation_depth,
            "structure": self.structure,
            "reasoning_style": self.reasoning_style,
            "ask_clarification": self.ask_clarification,
            "check_understanding": self.check_understanding,
            "offer_suggestion": self.offer_suggestion,
            "suggestion_count_hint": self.suggestion_count_hint,
            "mediation_strategy": self.mediation_strategy,
            "intervention_bias": self.intervention_bias,
        }


class PersonalityContextBundle(BaseModel):
    """Internal container attached to HarmonyState. Never serialized wholesale into shared prompts."""

    enabled: bool = False
    mode: str = "disabled"
    inactive_reason: str = ""
    acting_user_consented_personalization: bool = False
    acting_user_consented_learning: bool = False
    has_profile: bool = False
    profile_version: Optional[int] = None
    acting_user_profile_snapshot: Dict[str, Any] = {}
    room_participant_summaries: List[Dict[str, Any]] = []  # Safe abstract prefs only, separated per user
    prior_situational: Optional[SituationalSnapshot] = None
    current_situational: Optional[SituationalSnapshot] = None
    detected_signals: List[EvidenceSignal] = []
    message_weight: float = 0.0
    policy: AdaptiveResponsePolicy = Field(default_factory=AdaptiveResponsePolicy)
    forbidden_personality_tokens: List[str] = []
    is_correction_message: bool = False
    avoid_check_ins_detected: bool = False
    error_code: str = ""
