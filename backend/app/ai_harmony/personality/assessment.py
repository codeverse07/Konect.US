from __future__ import annotations

from typing import Any, Dict, List
from app.ai_harmony.personality.types import NON_CLINICAL_DISCLAIMER

# Balanced 16-question non-clinical communication preference assessment:
# 4 questions per dimension (2 forward-keyed, 2 reverse-keyed) on a 1..5 Likert scale.
ASSESSMENT_QUESTIONS: List[Dict[str, Any]] = [
    # E/I: 0 = Introverted/Reflective (I), 100 = Extraverted/Expressive (E)
    {"id": "ei_1", "dimension": "dim_ei", "direction": 1, "text": "I prefer talking through thoughts out loud right away rather than pausing to write them privately first."},
    {"id": "ei_2", "dimension": "dim_ei", "direction": -1, "text": "I feel most comfortable reflecting quietly on my own before sharing my view in a conversation."},
    {"id": "ei_3", "dimension": "dim_ei", "direction": 1, "text": "Interactive back-and-forth energy helps me figure out what I really think."},
    {"id": "ei_4", "dimension": "dim_ei", "direction": -1, "text": "Too much rapid back-and-forth drains me; I prefer slower, thoughtful exchanges."},
    # S/N: 0 = Concrete/Practical (S), 100 = Intuitive/Conceptual (N)
    {"id": "sn_1", "dimension": "dim_sn", "direction": 1, "text": "I enjoy exploring big-picture patterns and possibilities before getting into specifics."},
    {"id": "sn_2", "dimension": "dim_sn", "direction": -1, "text": "I prefer concrete examples, clear facts, and real-world details over abstract ideas."},
    {"id": "sn_3", "dimension": "dim_sn", "direction": 1, "text": "Metaphors and open-ended 'what if' questions help me understand a situation better."},
    {"id": "sn_4", "dimension": "dim_sn", "direction": -1, "text": "Step-by-step practical takeaways are more helpful to me than broad theories."},
    # T/F: 0 = Analytical/Task (T), 100 = Empathetic/Values (F)
    {"id": "tf_1", "dimension": "dim_tf", "direction": 1, "text": "In disagreements, feeling emotionally acknowledged matters to me before jumping into logic."},
    {"id": "tf_2", "dimension": "dim_tf", "direction": -1, "text": "I prefer objective, direct analysis of the issue over focusing heavily on feelings."},
    {"id": "tf_3", "dimension": "dim_tf", "direction": 1, "text": "I weigh personal values and relational harmony heavily when deciding how to respond."},
    {"id": "tf_4", "dimension": "dim_tf", "direction": -1, "text": "Fairness and logical consistency guide my decisions more than keeping everyone comfortable."},
    # J/P: 0 = Flexible/Exploratory (P), 100 = Structured/Decisive (J)
    {"id": "jp_1", "dimension": "dim_jp", "direction": 1, "text": "I feel calmer when a conversation ends with a clear plan, summary, or next step."},
    {"id": "jp_2", "dimension": "dim_jp", "direction": -1, "text": "I prefer keeping options open and exploring freely rather than deciding too quickly."},
    {"id": "jp_3", "dimension": "dim_jp", "direction": 1, "text": "Bullet points, clear agendas, and structured steps help me stay focused."},
    {"id": "jp_4", "dimension": "dim_jp", "direction": -1, "text": "I like adapting spontaneously in conversation instead of following a fixed structure."},
]

DIMENSION_META: Dict[str, Dict[str, str]] = {
    "dim_ei": {"low_letter": "I", "high_letter": "E", "low_label": "Reflective", "high_label": "Expressive"},
    "dim_sn": {"low_letter": "S", "high_letter": "N", "low_label": "Concrete", "high_label": "Conceptual"},
    "dim_tf": {"low_letter": "T", "high_letter": "F", "low_label": "Analytical", "high_label": "Empathetic"},
    "dim_jp": {"low_letter": "P", "high_letter": "J", "low_label": "Flexible", "high_label": "Structured"},
}

SCALE_OPTIONS = [
    {"value": 1, "label": "Strongly disagree"},
    {"value": 2, "label": "Disagree"},
    {"value": 3, "label": "Neutral"},
    {"value": 4, "label": "Agree"},
    {"value": 5, "label": "Strongly agree"},
]


def get_assessment_payload() -> Dict[str, Any]:
    return {
        "disclaimer": NON_CLINICAL_DISCLAIMER,
        "scale": SCALE_OPTIONS,
        "total_questions": len(ASSESSMENT_QUESTIONS),
        "questions": [{"id": q["id"], "dimension": q["dimension"], "text": q["text"]} for q in ASSESSMENT_QUESTIONS],
    }


def score_assessment(answers: Dict[str, int]) -> Dict[str, Any]:
    """
    Deterministically scores partial or full answers (1..5 Likert scale).
    Returns continuous 0..100 preference scores, completion ratio, confidence,
    and optional derived 4-letter preference label (only when >= 3 answered per dim).
    """
    buckets: Dict[str, List[float]] = {k: [] for k in DIMENSION_META}
    valid_answers: Dict[str, int] = {}

    for q in ASSESSMENT_QUESTIONS:
        raw = answers.get(q["id"])
        if raw is None:
            continue
        try:
            val = int(raw)
        except (TypeError, ValueError):
            continue
        if not (1 <= val <= 5):
            continue
        valid_answers[q["id"]] = val
        # Normalize 1..5 -> 0..100 (reverse-key if direction == -1)
        oriented = val if q["direction"] == 1 else (6 - val)
        score_100 = (oriented - 1) * 25.0
        buckets[q["dimension"]].append(score_100)

    scores: Dict[str, float] = {}
    dim_counts: Dict[str, int] = {}
    for dim, vals in buckets.items():
        dim_counts[dim] = len(vals)
        if vals:
            scores[dim] = round(sum(vals) / len(vals), 1)
        else:
            scores[dim] = 50.0

    answered = len(valid_answers)
    total = len(ASSESSMENT_QUESTIONS)
    completion = answered / max(1, total)

    # Clarity reflects distance from 50 (midpoint); confidence scales with completion + clarity
    avg_clarity = sum(abs(s - 50.0) / 50.0 for s in scores.values()) / 4.0
    confidence = round(min(0.88, max(0.0, completion * (0.55 + 0.33 * avg_clarity))), 2)

    all_dims_sufficient = all(c >= 3 for c in dim_counts.values())
    derived_label = ""
    if all_dims_sufficient:
        derived_label = (
            ("E" if scores["dim_ei"] >= 50.0 else "I")
            + ("N" if scores["dim_sn"] >= 50.0 else "S")
            + ("F" if scores["dim_tf"] >= 50.0 else "T")
            + ("J" if scores["dim_jp"] >= 50.0 else "P")
        )

    # Derive initial declared-style hints ONLY softly (returned as suggestions, not forced overrides)
    suggested_prefs = {
        "depth": "detailed" if scores["dim_sn"] >= 60 else ("concise" if scores["dim_ei"] >= 60 and scores["dim_jp"] >= 60 else "balanced"),
        "tone": "warm_empathetic" if scores["dim_tf"] >= 55 else "direct_analytical",
        "structure": "structured" if scores["dim_jp"] >= 58 else "flexible",
        "reasoning": "examples" if scores["dim_sn"] < 48 else ("conceptual" if scores["dim_sn"] > 58 else "balanced"),
    }

    return {
        "scores": scores,
        "dimension_counts": dim_counts,
        "answered_count": answered,
        "total_questions": total,
        "completion_ratio": round(completion, 2),
        "confidence": confidence,
        "baseline_type_label": derived_label,
        "is_complete": answered == total,
        "valid_answers": valid_answers,
        "suggested_prefs": suggested_prefs,
        "disclaimer": NON_CLINICAL_DISCLAIMER,
    }
