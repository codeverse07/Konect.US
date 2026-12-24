from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Dict, Optional

# Strictly forbid inferring sensitive personal attributes
SENSITIVE_ATTRIBUTE_BLOCKLIST = {
    "race", "ethnicity", "religion", "political_affiliation", "politics",
    "sexual_orientation", "gender_identity", "medical_diagnosis", "mental_illness",
    "disability", "income", "financial_status", "caste", "nationality",
}

GREETING_ONLY_RE = re.compile(
    r"^(hi+|hello+|hey+|good (morning|afternoon|evening)|thanks?|thank you|ok+|okay+|sure|got it|cool|bye|gn|gm|hmm+|yup|yep|no+|yes+)[.!,\s]*$",
    re.IGNORECASE,
)


def clamp(value: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, float(value)))


def ema_update(old_score: float, evidence_score: float, alpha: float) -> float:
    """
    Core Stage 1B update formula from DOCX Section 7:
        P_new = P_old + alpha * (E - P_old)
    """
    a = max(0.0, min(1.0, float(alpha)))
    return round(clamp(float(old_score) + a * (float(evidence_score) - float(old_score))), 2)


def decay_toward_neutral(current: float, neutral: float, decay_rate: float) -> float:
    """Gently pulls temporary situational scores back toward baseline/neutral."""
    return ema_update(current, neutral, max(0.0, min(1.0, decay_rate)))


def compute_message_evidence_weight(content: str, is_correction: bool = False) -> float:
    """
    Differentiates signal quality so greetings like 'hello' carry ~0 weight,
    while thoughtful statements or explicit self-reports carry higher weight.
    """
    text = (content or "").strip()
    if not text:
        return 0.0
    if is_correction:
        return 1.0
    if GREETING_ONLY_RE.match(text):
        return 0.0
    words = text.split()
    n = len(words)
    if n <= 2:
        return 0.05
    if n <= 5:
        return 0.25
    if n <= 12:
        return 0.60
    if n <= 30:
        return 0.85
    return 1.0


def compute_derived_type_label(dim_ei: float, dim_sn: float, dim_tf: float, dim_jp: float, baseline_confidence: float) -> str:
    """Returns optional non-clinical 4-letter label only when baseline confidence >= 0.45."""
    if baseline_confidence < 0.45:
        return ""
    return (
        ("E" if dim_ei >= 50.0 else "I")
        + ("N" if dim_sn >= 50.0 else "S")
        + ("F" if dim_tf >= 50.0 else "T")
        + ("J" if dim_jp >= 50.0 else "P")
    )


def apply_behavioral_signal(
    existing_entry: Optional[Dict[str, Any]],
    *,
    evidence_value: float,
    signal_confidence: float,
    base_alpha: float,
    message_weight: float,
    is_user_override: bool = False,
) -> tuple[Dict[str, Any], float, float, float]:
    """
    Updates a single behavioural dimension entry using conservative EMA.
    Returns (updated_entry, old_score, new_score, alpha_applied).
    Respects user locks (locked_by_user=True) unless is_user_override=True.
    """
    now_iso = datetime.now(timezone.utc).isoformat()
    entry = dict(existing_entry or {})
    old_score = float(entry.get("score", 50.0))
    old_conf = float(entry.get("confidence", 0.0))
    old_count = int(entry.get("evidence_count", 0))
    locked = bool(entry.get("locked_by_user", False))

    if locked and not is_user_override:
        return entry, old_score, old_score, 0.0

    if is_user_override:
        new_score = round(clamp(evidence_value), 2)
        updated = {
            "score": new_score,
            "confidence": 0.95,
            "evidence_count": old_count + 1,
            "locked_by_user": True,
            "updated_at": now_iso,
        }
        return updated, old_score, new_score, 1.0

    effective_alpha = round(max(0.0, min(0.35, base_alpha * max(0.0, signal_confidence) * max(0.0, message_weight))), 4)
    if effective_alpha <= 0.0:
        return entry, old_score, old_score, 0.0

    new_score = ema_update(old_score, evidence_value, effective_alpha)
    new_count = old_count + 1
    # Confidence grows asymptotically with repeated independent evidence, capped at 0.90
    new_conf = round(min(0.90, max(old_conf, 1.0 - (1.0 / (1.0 + 0.35 * new_count))) * max(0.5, signal_confidence)), 3)

    updated = {
        "score": new_score,
        "confidence": new_conf,
        "evidence_count": new_count,
        "locked_by_user": False,
        "updated_at": now_iso,
    }
    return updated, old_score, new_score, effective_alpha


def is_allowed_dimension_key(key: str) -> bool:
    return key.lower().strip() not in SENSITIVE_ATTRIBUTE_BLOCKLIST
