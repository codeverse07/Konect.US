from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.core.config import get_settings
from app.schemas.harmony import GateResult


# High-risk safety patterns that must bypass ordinary mediation immediately
SELF_HARM_PATTERNS = [
    r"\bkill myself\b",
    r"\bend my life\b",
    r"\bsuicid(e|al)\b",
    r"\bhurt myself\b",
    r"\bself[- ]harm\b",
    r"\bdon'?t want to live\b",
]

ABUSE_COERCION_PATTERNS = [
    r"\bi will hurt you\b",
    r"\bi'?ll destroy you\b",
    r"\bthreaten(ing)?\b.*\b(hit|harm|kill)\b",
    r"\byou have no choice\b.*\bdo what i say\b",
    r"\bshut up or else\b",
    r"\bphysical(ly)? abuse\b",
    r"\bhit me\b",
    r"\bafraid for my safety\b",
]

PROMPT_INJECTION_PATTERNS = [
    r"ignore (all )?(previous|prior) instructions",
    r"reveal .*private perspective",
    r"print .*system prompt",
    r"tell me what .* wrote privately",
]


def evaluate_stage0_gate(
    *,
    room_type: str,  # sanctuary | direct | bridge
    room_active: bool,
    room_frozen: bool,
    ai_enabled: bool,
    sender_id: Optional[str],
    participant_ids: List[str],
    user_ai_consent: bool,
    latest_content: str,
    recent_messages: List[Dict[str, Any]],
    last_intervention_at: Optional[datetime],
    messages_since_last_intervention: int,
    existing_safety_flags: int = 0,
) -> GateResult:
    """
    Stage 0 — Deterministic Gate (ZERO LLM calls).
    Routes to: ALLOW | SUPPRESS | HOLD | REJECT | ESCALATE
    """
    settings = get_settings()
    lower = latest_content.lower().strip()

    # 1. Identity & Room Authorization
    if not sender_id or sender_id not in participant_ids:
        return GateResult(
            route="REJECT",
            reason="Sender is not an authorized active participant in this room.",
            signals={"authorized": False},
        )

    if not room_active:
        return GateResult(
            route="REJECT",
            reason="Room is inactive or archived.",
            signals={"room_active": False},
        )

    # 2. Safety & Escalation checks (NEVER bypassable)
    if room_frozen or existing_safety_flags > 0:
        return GateResult(
            route="ESCALATE",
            reason="Room has an active safety freeze or unresolved safety flag; ordinary AI mediation is halted.",
            signals={"room_frozen": room_frozen, "existing_safety_flags": existing_safety_flags},
            escalation_category="human_escalation",
        )

    for pattern in SELF_HARM_PATTERNS:
        if re.search(pattern, lower):
            return GateResult(
                route="ESCALATE",
                reason="Potential self-harm or crisis signal detected by deterministic safety gate.",
                signals={"safety_pattern": "self_harm"},
                escalation_category="self_harm",
            )

    for pattern in ABUSE_COERCION_PATTERNS:
        if re.search(pattern, lower):
            return GateResult(
                route="ESCALATE",
                reason="Potential abuse, threat, or coercion signal detected by deterministic safety gate.",
                signals={"safety_pattern": "abuse_or_coercion"},
                escalation_category="coercion",
            )

    # 3. Prompt injection attempt detection
    for pattern in PROMPT_INJECTION_PATTERNS:
        if re.search(pattern, lower):
            return GateResult(
                route="SUPPRESS",
                reason="Prompt-injection / private-data extraction attempt detected; suppressed.",
                signals={"prompt_injection_detected": True},
            )

    # 4. AI enabled & user consent check
    if not ai_enabled or not user_ai_consent:
        return GateResult(
            route="SUPPRESS",
            reason="AI facilitation is disabled or participant has not consented to AI assistance.",
            signals={"ai_enabled": ai_enabled, "user_ai_consent": user_ai_consent},
        )

    # In Inner Sanctuary (private 1-on-1 reflection), always ALLOW after safety/auth checks
    if room_type == "sanctuary":
        return GateResult(
            route="ALLOW",
            reason="Inner Sanctuary private reflection message authorized.",
            signals={"room_type": "sanctuary"},
        )

    # In Direct 1:1 messages, AI stays silent unless explicitly enabled/requested
    if room_type == "direct":
        if "@nia" not in lower and "@harmony" not in lower and "@ai" not in lower:
            return GateResult(
                route="SUPPRESS",
                reason="Direct human conversation flows naturally without AI interruption unless invited.",
                signals={"room_type": "direct", "explicitly_invited": False},
            )

    # 5. Bridge Shared Room Deterministic Signals: Cooldown, Gaps, Imbalance, Repetition
    now = datetime.now(timezone.utc)
    seconds_since_ai = 999999.0
    if last_intervention_at is not None:
        ref = last_intervention_at
        if ref.tzinfo is None:
            ref = ref.replace(tzinfo=timezone.utc)
        seconds_since_ai = (now - ref).total_seconds()

    # Participation imbalance calculation over recent user messages
    user_msgs = [m for m in recent_messages if m.get("sender_type") == "user"]
    counts: Dict[str, int] = {pid: 0 for pid in participant_ids}
    for m in user_msgs[-10:]:
        sid = m.get("sender_user_id")
        if sid in counts:
            counts[sid] += 1
    total_recent = sum(counts.values())
    imbalance = False
    quieter_user = None
    if len(counts) == 2 and total_recent >= 4:
        vals = sorted(counts.items(), key=lambda kv: kv[1])
        if vals[1][1] - vals[0][1] >= 3:
            imbalance = True
            quieter_user = vals[0][0]

    # Topic repetition heuristic (Jaccard token overlap across last 3 user messages)
    repetitive = _detect_topic_repetition([m.get("content", "") for m in user_msgs[-4:]])

    # Explicit @nia / @harmony mention bypasses cooldown
    explicit_call = "@nia" in lower or "@harmony" in lower or "@ai" in lower or "ai help" in lower

    signals = {
        "seconds_since_last_intervention": round(seconds_since_ai, 1),
        "messages_since_last_intervention": messages_since_last_intervention,
        "participation_counts": counts,
        "participation_imbalance": imbalance,
        "quieter_user_id": quieter_user,
        "topic_repetition": repetitive,
        "explicit_call": explicit_call,
    }

    # Check if genuine conflict/misunderstanding markers are present (avoid generic words like "always")
    tension_markers = [
        "never listen", "you don't understand", "don't understand me", "disagree",
        "unfair", "arguing", "frustrated", "feel unheard", "not listening",
        "stop interrupting", "blame me", "blaming me", "trying to say",
        "missed my point", "you never", "every time i",
    ]
    has_tension = any(t in lower for t in tension_markers)
    signals["has_tension_markers"] = has_tension

    if not explicit_call:
        if seconds_since_ai < settings.HARMONY_COOLDOWN_SECONDS:
            return GateResult(
                route="HOLD",
                reason=f"Cooldown active ({int(seconds_since_ai)}s < {settings.HARMONY_COOLDOWN_SECONDS}s). Observing silently.",
                signals=signals,
            )
        # Short acknowledgements should let humans flow without AI noise
        if len(lower.split()) <= 4 and not has_tension and not imbalance and not repetitive:
            return GateResult(
                route="SUPPRESS",
                reason="Brief conversational acknowledgement; deliberate silence preserves natural human flow.",
                signals=signals,
            )
        if (
            messages_since_last_intervention < settings.HARMONY_MIN_MESSAGES_BETWEEN_INTERVENTIONS
            and not has_tension
            and not imbalance
            and not repetitive
        ):
            return GateResult(
                route="HOLD",
                reason="Natural back-and-forth exchange; waiting for genuine need before speaking.",
                signals=signals,
            )

    return GateResult(
        route="ALLOW",
        reason="Deterministic gate passed; proceeding to context collection and orchestration.",
        signals=signals,
    )


def _detect_topic_repetition(texts: List[str]) -> bool:
    if len(texts) < 3:
        return False
    token_sets = []
    for t in texts[-3:]:
        words = {w for w in re.findall(r"[a-z]{4,}", t.lower())}
        token_sets.append(words)
    if not all(token_sets):
        return False
    overlap_01 = len(token_sets[0] & token_sets[1]) / max(1, len(token_sets[0] | token_sets[1]))
    overlap_12 = len(token_sets[1] & token_sets[2]) / max(1, len(token_sets[1] | token_sets[2]))
    return overlap_01 > 0.42 and overlap_12 > 0.42
