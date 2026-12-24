from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.ai_harmony.personality.scorer import clamp, decay_toward_neutral, ema_update
from app.ai_harmony.personality.types import (
    AdaptiveResponsePolicy,
    SituationalSnapshot,
)


def merge_situational_state(
    prior: Optional[SituationalSnapshot],
    evidence: SituationalSnapshot,
    *,
    alpha: float = 0.55,
    decay: float = 0.15,
    is_correction: bool = False,
) -> SituationalSnapshot:
    """Updates short-term situational state (Level C) separately from permanent traits."""
    if prior is None:
        return evidence

    eff_alpha = 0.90 if is_correction else alpha

    def _blend(old_v: float, new_v: float, neutral_v: float) -> float:
        decayed = decay_toward_neutral(old_v, neutral_v, decay)
        return round(clamp(ema_update(decayed, new_v, eff_alpha)), 1)

    return SituationalSnapshot(
        current_intent=evidence.current_intent or prior.current_intent,
        expressed_emotion=evidence.expressed_emotion if evidence.expressed_emotion != "neutral" else prior.expressed_emotion,
        communication_tone=evidence.communication_tone if evidence.communication_tone != "neutral" else prior.communication_tone,
        current_topic=evidence.current_topic or prior.current_topic,
        anger=_blend(prior.anger, evidence.anger, 10.0),
        frustration=_blend(prior.frustration, evidence.frustration, 15.0),
        confusion=_blend(prior.confusion, evidence.confusion, 15.0),
        emotional_intensity=_blend(prior.emotional_intensity, evidence.emotional_intensity, 20.0),
        defensiveness=_blend(prior.defensiveness, evidence.defensiveness, 15.0),
        escalation_risk=_blend(prior.escalation_risk, evidence.escalation_risk, 10.0),
        advice_readiness=_blend(prior.advice_readiness, evidence.advice_readiness, 55.0),
        needs_hint=evidence.needs_hint if evidence.needs_hint != "observe" else prior.needs_hint,
    )


def _extract_effective_pref(profile_snapshot: Dict[str, Any], key: str, default: float = 50.0, min_ev: int = 2, conf_floor: float = 0.45) -> float:
    """
    Strict precedence:
      1. User-declared explicit preference
      2. Locked user override on behavioural score
      3. Inferred behavioural score (only if confidence >= conf_floor & evidence >= min_ev)
      4. Neutral default (50.0)
    """
    declared = profile_snapshot.get("declared_prefs") or {}
    if key == "conciseness" and declared.get("depth") == "concise":
        return 82.0
    if key == "conciseness" and declared.get("depth") == "detailed":
        return 18.0
    if key == "directness" and declared.get("tone") == "direct_analytical":
        return 78.0
    if key == "directness" and declared.get("tone") == "warm_empathetic":
        return 25.0
    if key == "structure_preference" and declared.get("structure") == "structured":
        return 82.0
    if key == "structure_preference" and declared.get("structure") == "flexible":
        return 22.0
    if key == "concrete_vs_abstract" and declared.get("reasoning") == "examples":
        return 80.0
    if key == "concrete_vs_abstract" and declared.get("reasoning") == "conceptual":
        return 20.0

    beh = (profile_snapshot.get("behavioral_scores") or {}).get(key)
    if isinstance(beh, dict):
        score = float(beh.get("score", default))
        conf = float(beh.get("confidence", 0.0))
        ev_cnt = int(beh.get("evidence_count", 0))
        if beh.get("locked_by_user"):
            return score
        if ev_cnt >= min_ev and conf >= conf_floor:
            return score
    return default


def build_single_user_summary(profile_snapshot: Dict[str, Any], *, min_ev: int = 2, conf_floor: float = 0.45) -> Dict[str, Any]:
    """
    Distills a user's permitted profile into abstract, non-identifying communication preferences.
    Strips 4-letter type labels, assessment answers, and raw observations so shared rooms never leak them.
    """
    if not profile_snapshot:
        return {"has_prefs": False}

    dim_ei = float(profile_snapshot.get("dim_ei", 50.0))
    dim_sn = float(profile_snapshot.get("dim_sn", 50.0))
    dim_tf = float(profile_snapshot.get("dim_tf", 50.0))
    dim_jp = float(profile_snapshot.get("dim_jp", 50.0))
    base_conf = float(profile_snapshot.get("baseline_confidence", 0.0))
    declared = profile_snapshot.get("declared_prefs") or {}

    conc = _extract_effective_pref(profile_snapshot, "conciseness", 50.0, min_ev, conf_floor)
    direct = _extract_effective_pref(profile_snapshot, "directness", 50.0, min_ev, conf_floor)
    concrete = _extract_effective_pref(
        profile_snapshot,
        "concrete_vs_abstract",
        (100.0 - dim_sn) if base_conf >= 0.45 else 50.0,
        min_ev,
        conf_floor,
    )
    struct = _extract_effective_pref(
        profile_snapshot,
        "structure_preference",
        dim_jp if base_conf >= 0.45 else 50.0,
        min_ev,
        conf_floor,
    )
    disagree = _extract_effective_pref(profile_snapshot, "disagreement_comfort", 50.0, min_ev, conf_floor)
    suggest = _extract_effective_pref(profile_snapshot, "suggestion_receptiveness", 50.0, min_ev, conf_floor)
    expressive = _extract_effective_pref(
        profile_snapshot,
        "emotional_expression",
        dim_ei if base_conf >= 0.45 else 50.0,
        min_ev,
        conf_floor,
    )
    reassurance = _extract_effective_pref(profile_snapshot, "reassurance_seeking", 50.0, min_ev, conf_floor)
    empathy_pref = dim_tf if base_conf >= 0.45 else 50.0

    return {
        "has_prefs": True,
        "conciseness": round(conc, 1),
        "directness": round(direct, 1),
        "concrete_vs_abstract": round(concrete, 1),
        "structure_preference": round(struct, 1),
        "disagreement_comfort": round(disagree, 1),
        "suggestion_receptiveness": round(suggest, 1),
        "emotional_expression": round(expressive, 1),
        "reassurance_seeking": round(reassurance, 1),
        "empathy_priority": round(empathy_pref, 1),
        "avoid_check_ins": bool(declared.get("avoid_check_ins", False)),
    }


def build_adaptive_policy(
    *,
    room_type: str,
    mode: str,
    acting_summary: Dict[str, Any],
    participant_summaries: List[Dict[str, Any]],
    situational: SituationalSnapshot,
    signals_count: int = 0,
    inactive_reason: str = "",
) -> AdaptiveResponsePolicy:
    """
    Computes sanitized AdaptiveResponsePolicy capable of adapting tone, energy, depth,
    structure (bullets / single-focus / conversational / reflective), suggestions count,
    and whether to ask a follow-up or check understanding — without forcing repetitive scripts.
    """
    if mode == "disabled":
        return AdaptiveResponsePolicy(
            enabled=False,
            mode="disabled",
            inactive_reason=inactive_reason or "flag_disabled",
        )

    applied_prompt = mode in ("personalized", "adaptive")
    applied_intervention = mode == "adaptive"

    tone = "natural, warm, respectful"
    energy = "balanced"
    depth = "balanced"
    structure = "conversational"
    reasoning = "balanced"
    ask_clarify = situational.confusion >= 65
    check_understanding = False
    offer_suggestion = situational.advice_readiness >= 52.0
    suggestion_count = "single"
    reframe_style = "neutral_balanced"
    mediation_strategy = "acknowledge_both_neutrally"
    intervention_bias = "neutral"
    guidance_parts: List[str] = []
    ui_notes: List[str] = []

    if room_type == "bridge" and len(participant_summaries) >= 2:
        valid = [p for p in participant_summaries if p.get("has_prefs")]
        if valid:
            avg_conc = sum(p["conciseness"] for p in valid) / len(valid)
            min_disagree = min(p["disagreement_comfort"] for p in valid)
            max_struct = max(p["structure_preference"] for p in valid)
            max_empathy = max(p["empathy_priority"] for p in valid)
            min_direct = min(p["directness"] for p in valid)
            max_direct = max(p["directness"] for p in valid)

            if avg_conc >= 65:
                depth = "concise"
                suggestion_count = "single"
                ui_notes.append("concise depth")
            elif avg_conc <= 35:
                depth = "detailed"
                suggestion_count = "multiple"
                ui_notes.append("thorough depth")

            if max_struct >= 62 and max_direct >= 60:
                structure = "structured_bullets"
                suggestion_count = "multiple"
                ui_notes.append("clear structure")

            if abs(max_direct - min_direct) >= 25 or (max_empathy >= 60 and max_direct >= 60):
                tone = "calm, respectful, clear and balanced"
                mediation_strategy = "acknowledge_feelings_briefly_then_offer_practical_next_step"
                guidance_parts.append(
                    "Balance both participants neutrally: briefly acknowledge emotions first, then give clear practical options."
                )
                ui_notes.append("balanced empathy + clarity")
            elif min_disagree <= 35:
                tone = "gentle, de-escalating, non-confrontational"
                reframe_style = "soft_curiosity_reframe"
                guidance_parts.append("Frame differences calmly as shared exploration rather than debate.")
                ui_notes.append("gentle framing")

        if situational.frustration >= 65 or situational.anger >= 65 or situational.escalation_risk >= 60:
            tone = "calm, grounding, de-escalating"
            energy = "calm"
            offer_suggestion = False
            suggestion_count = "none"
            ask_clarify = True
            check_understanding = True
            mediation_strategy = "de_escalate_slow_down_validate_both"
            guidance_parts.append("High tension right now: slow down, skip unsolicited advice, focus on de-escalation.")
            ui_notes.append("calm de-escalation")
            if applied_intervention:
                intervention_bias = "gentle_invite"
    else:
        # 1:1 (Inner Sanctuary / Direct @harmony)
        if acting_summary.get("has_prefs"):
            conc = acting_summary["conciseness"]
            direct = acting_summary["directness"]
            concrete = acting_summary["concrete_vs_abstract"]
            struct = acting_summary["structure_preference"]
            suggest = acting_summary["suggestion_receptiveness"]
            expressive = acting_summary["emotional_expression"]
            empathy = acting_summary["empathy_priority"]
            avoid_checks = bool(acting_summary.get("avoid_check_ins", False))

            if conc >= 66:
                depth = "concise"
                structure = "single_focus"
                suggestion_count = "single"
                guidance_parts.append("Focus on ONE clear point at a time; avoid dumping multiple suggestions.")
                ui_notes.append("concise / single focus")
            elif conc <= 34:
                depth = "detailed"
                suggestion_count = "multiple"
                guidance_parts.append("Provide thorough nuance or several practical angles.")
                ui_notes.append("detailed / multi-option")

            if direct >= 65 and situational.frustration < 60 and situational.anger < 60:
                tone = "direct, clear, practical, zero fluff"
                ask_clarify = False
                guidance_parts.append("Give a direct answer right away without hedging or therapist-style openings.")
                ui_notes.append("direct tone")
            elif empathy >= 60 or direct <= 34:
                tone = "warm, gentle, respectful"
                ui_notes.append("warm tone")

            if expressive >= 66:
                energy = "expressive"
                guidance_parts.append("Keep energy upbeat, conversational, and expressive.")
                ui_notes.append("expressive energy")
            elif expressive <= 34:
                energy = "calm"
                guidance_parts.append("Keep tone calm, spacious, and unhurried.")
                ui_notes.append("calm pacing")

            if concrete >= 65:
                reasoning = "practical_examples"
                guidance_parts.append("Use concrete, real-world examples or actionable steps.")
                ui_notes.append("practical examples")
            elif concrete <= 35:
                reasoning = "conceptual"
                guidance_parts.append("Explore bigger-picture patterns gently.")
                ui_notes.append("big-picture")

            if struct >= 65 and situational.advice_readiness >= 50:
                structure = "structured_bullets"
                suggestion_count = "multiple"
                guidance_parts.append("Use a crisp numbered or bulleted list.")
                ui_notes.append("structured list")
            elif struct <= 35 and depth != "concise":
                structure = "open_reflective"
                ui_notes.append("flexible flow")

            if suggest <= 34:
                offer_suggestion = False
                suggestion_count = "none"
                guidance_parts.append("Do not push advice; respect autonomy and listen.")
                ui_notes.append("listen first")
            elif suggest >= 70 and depth != "concise":
                offer_suggestion = True
                suggestion_count = "multiple"

            if avoid_checks or acting_summary.get("reassurance_seeking", 50.0) <= 30:
                check_understanding = False
                guidance_parts.append("User prefers natural conversation without checking 'am I understanding correctly'.")

        # Situational overlays (always override tone immediately for THIS turn only!)
        if situational.communication_tone == "energetic":
            energy = "expressive"
            tone = "lively, natural, engaging"
            check_understanding = False
            guidance_parts.append("Match the user's upbeat mood naturally without clinical phrasing.")
            ui_notes.append("energetic mood")
        elif situational.communication_tone == "casual":
            energy = "balanced"
            check_understanding = False
            guidance_parts.append("Keep this casual and conversational; no reflective therapy framing needed.")
            ui_notes.append("casual flow")

        if situational.anger >= 65 or situational.frustration >= 65 or situational.defensiveness >= 65:
            tone = "calm, validating, autonomy-supportive"
            energy = "calm"
            offer_suggestion = False
            suggestion_count = "none"
            ask_clarify = False
            structure = "conversational"
            guidance_parts.append("Acknowledge tension cleanly and protect user autonomy before proposing options.")
            ui_notes.append("autonomy-supportive")
            if applied_intervention:
                intervention_bias = "gentle_invite"
        elif situational.confusion >= 65:
            ask_clarify = True
            check_understanding = False if (acting_summary.get("avoid_check_ins")) else True
            guidance_parts.append("Untangle uncertainty with one concrete question or focused step.")
            ui_notes.append("clarifying")
        elif situational.advice_readiness >= 75 and offer_suggestion:
            if structure == "conversational" and suggestion_count == "multiple":
                structure = "structured_bullets"
            ui_notes.append("practical options")

    if not offer_suggestion:
        suggestion_count = "none"

    if mode == "observation_only":
        user_note = "Observation-only mode: signals logged privately without changing this reply."
    elif ui_notes:
        user_note = f"Adapted ({', '.join(dict.fromkeys(ui_notes))}) based on permitted preferences and current context."
    else:
        user_note = "Natural balanced style applied."

    return AdaptiveResponsePolicy(
        enabled=True,
        mode=mode,  # type: ignore[arg-type]
        inactive_reason=inactive_reason,
        tone=tone,
        energy_level=energy,  # type: ignore[arg-type]
        explanation_depth=depth,  # type: ignore[arg-type]
        structure=structure,  # type: ignore[arg-type]
        reasoning_style=reasoning,  # type: ignore[arg-type]
        ask_clarification=ask_clarify,
        check_understanding=check_understanding,
        offer_suggestion=offer_suggestion,
        suggestion_count_hint=suggestion_count,  # type: ignore[arg-type]
        reframe_style=reframe_style,
        mediation_strategy=mediation_strategy,
        intervention_bias=intervention_bias,  # type: ignore[arg-type]
        directive_summary=" ".join(guidance_parts),
        user_facing_note=user_note,
        applied_to_prompt=applied_prompt,
        applied_to_intervention=applied_intervention,
        signals_count=signals_count,
        situational=situational,
    )
