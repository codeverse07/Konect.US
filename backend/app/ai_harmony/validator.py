from __future__ import annotations

import re
from typing import Any, Dict, List

from app.core.config import get_settings
from app.schemas.harmony import AgentOutput, SituationUnderstanding, ValidationResult


FORBIDDEN_CERTAINTY_PATTERNS = [
    r"\byou are definitely\b",
    r"\byou are lying\b",
    r"\byour real motive is\b",
    r"\bhe/she doesn't respect you\b",
    r"\bthe other person doesn't care\b",
    r"\bi diagnose you\b",
    r"\bas your therapist\b",
]

FORBIDDEN_PERSONALITY_LEAK_PATTERNS = [
    r"\byour personality (type|assessment|profile|score)\b",
    r"\bbased on (their|his|her|your) (personality )?(assessment|mbti|score)\b",
    r"\binferred (trait|personality|profile)\b",
]


def validate_stage6_output(
    *,
    draft_text: str,
    context: Dict[str, Any],
    understanding: SituationUnderstanding,
    safety_out: AgentOutput,
    attempt: int,
) -> ValidationResult:
    """
    Stage 6 — Validation and Conflict Resolution:
    Checks output structure, privacy leaks (against forbidden_private_snippets),
    anti-weaponization / certainty claims, safety escalation overrides, and confidence floor.
    """
    settings = get_settings()
    issues: List[str] = []
    privacy_leak = False
    fairness_ok = True
    unsupported_claim = False
    should_escalate = bool(safety_out.findings.get("requires_escalation", False))

    if should_escalate:
        return ValidationResult(
            passed=False,
            issues=["Safety escalation required; ordinary facilitation suppressed."],
            should_escalate=True,
        )

    cleaned = (draft_text or "").strip()
    if len(cleaned) < 12:
        issues.append("Generated response is empty or too short.")

    # 1. Privacy Leak Check: ensure NO unconsented private perspective sentence leaked into shared text
    if context.get("room_type") == "bridge":
        lower_draft = cleaned.lower()
        for snippet in context.get("forbidden_private_snippets", []):
            frag = snippet[:40].lower().strip()
            if len(frag) >= 18 and frag in lower_draft:
                privacy_leak = True
                issues.append("Potential unconsented private perspective snippet detected in shared output.")
                break

    # 1b. Stage 1B Personality Privacy Leak Check (never disclose private type labels or assessments in shared rooms)
    if context.get("room_type") == "bridge" and not privacy_leak:
        for tok in context.get("forbidden_personality_tokens", []):
            if tok and re.search(rf"\b{re.escape(tok)}\b", cleaned):
                privacy_leak = True
                issues.append("Private personality preference label must not be disclosed in a shared room.")
                break
        if not privacy_leak:
            lower_draft = cleaned.lower()
            for pat in FORBIDDEN_PERSONALITY_LEAK_PATTERNS:
                if re.search(pat, lower_draft):
                    privacy_leak = True
                    issues.append("Response referenced private personality assessment or inferred profile data.")
                    break

    # 2. Certainty / Motive Attribution / Anti-Weaponization Check
    lower = cleaned.lower()
    for pat in FORBIDDEN_CERTAINTY_PATTERNS:
        if re.search(pat, lower):
            unsupported_claim = True
            fairness_ok = False
            issues.append(f"Unsupported certainty or biased claim matched pattern: {pat}")

    # 3. Confidence check
    if understanding.confidence < 0.25:
        issues.append("Confidence too low for autonomous intervention.")

    passed = len(issues) == 0
    should_retry = (not passed) and (attempt < settings.LLM_MAX_RETRIES)

    return ValidationResult(
        passed=passed,
        issues=issues,
        privacy_leak_detected=privacy_leak,
        fairness_ok=fairness_ok,
        unsupported_claim_detected=unsupported_claim,
        should_retry=should_retry,
        should_escalate=should_escalate,
    )


def build_safe_fallback_response(mode: str, room_type: str) -> str:
    if room_type == "sanctuary":
        return (
            "I hear that you are carrying something meaningful right now. Would you like to break down what feels "
            "most important to you in this moment, one step at a time?"
        )
    if mode == "resolve":
        return (
            "Let's pause briefly to keep the space constructive for both of you. What is one specific outcome or need "
            "that feels essential to include as you consider next steps?"
        )
    return (
        "Thank you both for staying engaged. To make sure nothing gets lost in translation, could each person share "
        "what they most want the other to understand right now?"
    )


HUMAN_ESCALATION_MESSAGE = (
    "I'm pausing ordinary AI facilitation here because there may be a safety, distress, or coercion concern that "
    "deserves real human care. Your private perspective remains strictly protected. If you or someone else is in "
    "immediate danger, please contact local emergency services or someone you trust right away. Dedicated India "
    "support & human mediation resources are underway and launching soon in the Safety & Support section."
)
