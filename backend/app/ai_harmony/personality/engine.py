from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from app.ai_harmony.personality.behavior_analyzer import (
    analyze_message_behavior,
    detect_avoid_check_ins,
)
from app.ai_harmony.personality.policy import (
    build_adaptive_policy,
    build_single_user_summary,
    merge_situational_state,
)
from app.ai_harmony.personality.repository import (
    apply_observations_idempotent,
    get_conversation_state,
    get_or_create_profile,
    get_profile,
    get_user_personality_consents,
    save_conversation_state,
    serialize_profile_snapshot,
    state_row_to_snapshot,
)
from app.ai_harmony.personality.types import (
    ALL_16_TYPE_LABELS,
    AdaptiveResponsePolicy,
    PersonalityContextBundle,
)
from app.core.config import get_settings

logger = logging.getLogger("konect.harmony.personality")


def resolve_effective_mode() -> str:
    s = get_settings()
    if not s.PERSONALITY_ENGINE_ENABLED:
        return "disabled"
    if s.PERSONALITY_OBSERVATION_ONLY:
        return "observation_only"
    if s.PERSONALITY_ADAPTIVE_INTERVENTIONS:
        return "adaptive"
    if s.PERSONALITY_PERSONALIZED_RESPONSES:
        return "personalized"
    return "observation_only"


def get_feature_flags_snapshot() -> Dict[str, Any]:
    s = get_settings()
    return {
        "personality_engine_enabled": bool(s.PERSONALITY_ENGINE_ENABLED),
        "observation_only": bool(s.PERSONALITY_OBSERVATION_ONLY),
        "personalized_responses": bool(s.PERSONALITY_PERSONALIZED_RESPONSES),
        "adaptive_interventions": bool(s.PERSONALITY_ADAPTIVE_INTERVENTIONS),
        "behavioral_updates_enabled": bool(s.PERSONALITY_BEHAVIORAL_UPDATES_ENABLED),
        "effective_mode": resolve_effective_mode(),
    }


def _collect_forbidden_tokens(profiles_snapshots: List[Dict[str, Any]]) -> List[str]:
    tokens: List[str] = []
    for snap in profiles_snapshots:
        lbl = str(snap.get("baseline_type_label") or "").strip().upper()
        if lbl in ALL_16_TYPE_LABELS:
            tokens.append(lbl)
    return list(dict.fromkeys(tokens))


def run_stage1b_realtime(
    db: Session,
    *,
    room_type: str,
    conversation_id: str,
    acting_user_id: str,
    participant_ids: List[str],
    latest_message: str,
    llm_understanding: Optional[Dict[str, Any]] = None,
) -> PersonalityContextBundle:
    """
    SYNCHRONOUS REAL-TIME PATH (Stage 1B — 0 extra LLM calls, strictly read-only on profile).
    Always returns an auditable bundle explaining enabled/disabled/inactive_reason/consent/profile status.
    """
    mode = resolve_effective_mode()
    if mode == "disabled":
        return PersonalityContextBundle(
            enabled=False,
            mode="disabled",
            inactive_reason="flag_disabled",
            policy=AdaptiveResponsePolicy(enabled=False, mode="disabled", inactive_reason="flag_disabled"),
        )

    settings = get_settings()
    try:
        consents = get_user_personality_consents(db, acting_user_id)
        can_personalize = consents["personality_personalization"]
        can_learn = consents["personality_behavioral_learning"]

        acting_prof_row = None
        acting_snap: Dict[str, Any] = {}
        if can_personalize or can_learn:
            acting_prof_row = get_profile(db, acting_user_id)
            acting_snap = serialize_profile_snapshot(acting_prof_row)

        raw_snapshots: List[Dict[str, Any]] = [acting_snap] if acting_snap else []
        participant_summaries: List[Dict[str, Any]] = []
        if room_type == "bridge":
            for pid in participant_ids:
                p_consents = get_user_personality_consents(db, pid)
                if not p_consents["personality_personalization"]:
                    continue
                snap = acting_snap if pid == acting_user_id else serialize_profile_snapshot(get_profile(db, pid))
                if snap:
                    if pid != acting_user_id:
                        raw_snapshots.append(snap)
                    participant_summaries.append(
                        build_single_user_summary(
                            snap,
                            min_ev=settings.PERSONALITY_MIN_EVIDENCE_FOR_PERSONALIZATION,
                            conf_floor=settings.PERSONALITY_CONFIDENCE_FLOOR,
                        )
                    )
        else:
            if can_personalize and acting_snap:
                participant_summaries.append(
                    build_single_user_summary(
                        acting_snap,
                        min_ev=settings.PERSONALITY_MIN_EVIDENCE_FOR_PERSONALIZATION,
                        conf_floor=settings.PERSONALITY_CONFIDENCE_FLOOR,
                    )
                )

        acting_summary = (
            build_single_user_summary(
                acting_snap,
                min_ev=settings.PERSONALITY_MIN_EVIDENCE_FOR_PERSONALIZATION,
                conf_floor=settings.PERSONALITY_CONFIDENCE_FLOOR,
            )
            if (can_personalize and acting_snap)
            else {"has_prefs": False}
        )

        # Zero-LLM real-time behavioural & situational signal extraction
        signals, sit_evidence, weight, is_correction = analyze_message_behavior(
            latest_message,
            llm_understanding=llm_understanding,
        )
        avoid_checks = detect_avoid_check_ins(latest_message)
        if avoid_checks and acting_summary.get("has_prefs"):
            acting_summary["avoid_check_ins"] = True

        prior_sit = state_row_to_snapshot(get_conversation_state(db, conversation_id, acting_user_id))
        merged_sit = merge_situational_state(
            prior_sit,
            sit_evidence,
            alpha=settings.PERSONALITY_EMA_ALPHA_SITUATIONAL,
            decay=settings.PERSONALITY_SITUATIONAL_DECAY,
            is_correction=is_correction,
        )

        effective_for_user = mode
        inactive_reason = ""
        if mode == "observation_only":
            inactive_reason = "observation_only_flag"
        elif mode in ("personalized", "adaptive") and not can_personalize:
            effective_for_user = "observation_only" if can_learn else "disabled"
            inactive_reason = "consent_missing"

        policy = build_adaptive_policy(
            room_type=room_type,
            mode=effective_for_user,
            acting_summary=acting_summary,
            participant_summaries=participant_summaries,
            situational=merged_sit,
            signals_count=len(signals),
            inactive_reason=inactive_reason,
        )

        return PersonalityContextBundle(
            enabled=effective_for_user != "disabled",
            mode=effective_for_user,
            inactive_reason=inactive_reason,
            acting_user_consented_personalization=can_personalize,
            acting_user_consented_learning=can_learn,
            has_profile=bool(acting_prof_row),
            profile_version=int(acting_prof_row.version) if acting_prof_row else None,
            acting_user_profile_snapshot=acting_snap,
            room_participant_summaries=participant_summaries,
            prior_situational=prior_sit,
            current_situational=merged_sit,
            detected_signals=signals,
            message_weight=weight,
            policy=policy,
            forbidden_personality_tokens=_collect_forbidden_tokens(raw_snapshots),
            is_correction_message=is_correction,
            avoid_check_ins_detected=avoid_checks,
        )
    except Exception as exc:
        err_name = type(exc).__name__
        logger.warning("Stage 1B real-time personality enrichment failed (%s); falling back to V1.", err_name)
        return PersonalityContextBundle(
            enabled=False,
            mode="disabled",
            inactive_reason="exception_fallback",
            error_code=err_name,
            policy=AdaptiveResponsePolicy(
                enabled=False,
                mode="disabled",
                inactive_reason="exception_fallback",
                fallback_used=True,
                error_code=err_name,
            ),
        )


def run_stage1b_background_learning(
    db: Session,
    *,
    room_id: str,
    room_type: str,
    conversation_id: str,
    user_id: str,
    source_message_id: Optional[str],
    latest_message: str,
    llm_understanding: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    BACKGROUND LEARNING PATH (Post-Response · Idempotent · Non-Blocking).
    NEVER runs if flag is OFF or user has NOT granted personality_behavioral_learning consent.
    """
    settings = get_settings()
    if not settings.PERSONALITY_ENGINE_ENABLED or not settings.PERSONALITY_BEHAVIORAL_UPDATES_ENABLED:
        return {"completed": False, "ran": False, "reason": "feature_flag_disabled", "observations_added": 0}

    try:
        consents = get_user_personality_consents(db, user_id)
        if not consents["personality_behavioral_learning"]:
            return {"completed": False, "ran": False, "reason": "consent_not_granted", "observations_added": 0}

        signals, sit_evidence, weight, is_correction = analyze_message_behavior(
            latest_message,
            llm_understanding=llm_understanding,
        )

        # Persist explicit "avoid check-ins" meta-correction across future conversations
        if detect_avoid_check_ins(latest_message):
            prof = get_or_create_profile(db, user_id)
            declared = dict(prof.declared_prefs_json or {})
            if not declared.get("avoid_check_ins"):
                declared["avoid_check_ins"] = True
                prof.declared_prefs_json = declared
                prof.version = int(prof.version or 1) + 1
                db.flush()

        prior_sit = state_row_to_snapshot(get_conversation_state(db, conversation_id, user_id))
        merged_sit = merge_situational_state(
            prior_sit,
            sit_evidence,
            alpha=settings.PERSONALITY_EMA_ALPHA_SITUATIONAL,
            decay=settings.PERSONALITY_SITUATIONAL_DECAY,
            is_correction=is_correction,
        )
        save_conversation_state(
            db,
            conversation_id=conversation_id,
            user_id=user_id,
            snapshot=merged_sit,
            source_message_id=source_message_id,
        )

        obs_added = apply_observations_idempotent(
            db,
            user_id=user_id,
            room_id=room_id,
            conversation_id=conversation_id,
            source_message_id=source_message_id,
            room_type=room_type,
            signals=signals,
            message_weight=weight,
            consent_snapshot=True,
        )
        db.commit()
        return {
            "completed": True,
            "ran": True,
            "reason": "ok",
            "observations_added": obs_added,
            "message_weight": weight,
        }
    except Exception as exc:
        err_name = type(exc).__name__
        logger.warning("Stage 1B background learning failed (%s); rolling back safely.", err_name)
        try:
            db.rollback()
        except Exception:
            pass
        return {
            "completed": False,
            "ran": False,
            "reason": f"error:{err_name}",
            "observations_added": 0,
        }
