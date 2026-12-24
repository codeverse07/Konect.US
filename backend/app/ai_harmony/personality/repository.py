from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai_harmony.personality.assessment import score_assessment
from app.ai_harmony.personality.scorer import (
    apply_behavioral_signal,
    clamp,
    compute_derived_type_label,
    ema_update,
    is_allowed_dimension_key,
)
from app.ai_harmony.personality.types import (
    BASELINE_DIMENSION_KEYS,
    BEHAVIORAL_KEYS,
    EvidenceSignal,
    SituationalSnapshot,
)
from app.core.audit import record_audit
from app.core.config import get_settings
from app.models.personality import (
    BehaviourObservation,
    ConversationState,
    PersonalityProfile,
    PersonalityScoreHistory,
)
from app.models.user import ConsentRecord


def get_latest_consent(db: Session, user_id: str, scope: str, default: bool = False) -> bool:
    rec = (
        db.query(ConsentRecord)
        .filter(ConsentRecord.user_id == user_id, ConsentRecord.scope == scope)
        .order_by(ConsentRecord.created_at.desc())
        .first()
    )
    return bool(rec.granted) if rec is not None else default


def get_user_personality_consents(db: Session, user_id: str) -> Dict[str, bool]:
    """
    Explicit opt-in model: returns False unless the user explicitly granted consent
    via /api/users/me/consents (or seeded opt-in).
    """
    return {
        "personality_personalization": get_latest_consent(db, user_id, "personality_personalization", default=False),
        "personality_behavioral_learning": get_latest_consent(db, user_id, "personality_behavioral_learning", default=False),
    }


def get_profile(db: Session, user_id: str) -> Optional[PersonalityProfile]:
    return db.query(PersonalityProfile).filter(PersonalityProfile.user_id == user_id).first()


def get_or_create_profile(db: Session, user_id: str) -> PersonalityProfile:
    prof = get_profile(db, user_id)
    if prof:
        return prof
    prof = PersonalityProfile(
        user_id=user_id,
        version=1,
        dim_ei=50.0,
        dim_sn=50.0,
        dim_tf=50.0,
        dim_jp=50.0,
        baseline_confidence=0.0,
        baseline_source="unset",
        baseline_type_label="",
        assessment_answers_json={},
        declared_prefs_json={},
        personal_values_json=[],
        decision_tendencies_json={},
        behavioral_scores_json={},
    )
    db.add(prof)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        prof = get_profile(db, user_id)
        if not prof:
            raise
    return prof


def serialize_profile_snapshot(prof: Optional[PersonalityProfile]) -> Dict[str, Any]:
    if not prof:
        return {}
    return {
        "user_id": prof.user_id,
        "version": prof.version,
        "dim_ei": prof.dim_ei,
        "dim_sn": prof.dim_sn,
        "dim_tf": prof.dim_tf,
        "dim_jp": prof.dim_jp,
        "baseline_confidence": prof.baseline_confidence,
        "baseline_source": prof.baseline_source,
        "baseline_type_label": prof.baseline_type_label,
        "declared_prefs": dict(prof.declared_prefs_json or {}),
        "personal_values": list(prof.personal_values_json or []),
        "decision_tendencies": dict(prof.decision_tendencies_json or {}),
        "behavioral_scores": dict(prof.behavioral_scores_json or {}),
    }


def get_conversation_state(db: Session, conversation_id: str, user_id: str) -> Optional[ConversationState]:
    return (
        db.query(ConversationState)
        .filter(ConversationState.conversation_id == conversation_id, ConversationState.user_id == user_id)
        .first()
    )


def state_row_to_snapshot(row: Optional[ConversationState]) -> Optional[SituationalSnapshot]:
    if not row:
        return None
    return SituationalSnapshot(
        current_intent=row.current_intent,
        expressed_emotion=row.expressed_emotion,
        communication_tone=row.communication_tone,
        current_topic=row.current_topic,
        anger=row.anger,
        frustration=row.frustration,
        confusion=row.confusion,
        emotional_intensity=row.emotional_intensity,
        defensiveness=row.defensiveness,
        escalation_risk=row.escalation_risk,
        advice_readiness=row.advice_readiness,
        needs_hint=row.needs_hint if row.needs_hint in ("clarification", "support", "practical", "observe") else "observe",
    )


def save_conversation_state(
    db: Session,
    *,
    conversation_id: str,
    user_id: str,
    snapshot: SituationalSnapshot,
    source_message_id: Optional[str],
) -> ConversationState:
    row = get_conversation_state(db, conversation_id, user_id)
    if row and source_message_id and row.last_message_id == source_message_id:
        # Idempotent guard: already processed this exact message
        return row
    if not row:
        row = ConversationState(conversation_id=conversation_id, user_id=user_id, turn_count=0)
        db.add(row)
    row.current_intent = snapshot.current_intent[:120]
    row.expressed_emotion = snapshot.expressed_emotion[:64]
    row.communication_tone = snapshot.communication_tone[:64]
    row.current_topic = snapshot.current_topic[:200]
    row.anger = snapshot.anger
    row.frustration = snapshot.frustration
    row.confusion = snapshot.confusion
    row.emotional_intensity = snapshot.emotional_intensity
    row.defensiveness = snapshot.defensiveness
    row.escalation_risk = snapshot.escalation_risk
    row.advice_readiness = snapshot.advice_readiness
    row.needs_hint = snapshot.needs_hint
    row.turn_count = int(row.turn_count or 0) + 1
    row.last_message_id = source_message_id
    db.flush()
    return row


def save_assessment_result(
    db: Session,
    *,
    user_id: str,
    answers: Dict[str, int],
    apply_suggested_prefs: bool = False,
) -> tuple[PersonalityProfile, Dict[str, Any]]:
    scored = score_assessment(answers)
    prof = get_or_create_profile(db, user_id)
    old_dims = {
        "dim_ei": prof.dim_ei,
        "dim_sn": prof.dim_sn,
        "dim_tf": prof.dim_tf,
        "dim_jp": prof.dim_jp,
    }
    prof.version = int(prof.version or 1) + 1
    prof.dim_ei = scored["scores"]["dim_ei"]
    prof.dim_sn = scored["scores"]["dim_sn"]
    prof.dim_tf = scored["scores"]["dim_tf"]
    prof.dim_jp = scored["scores"]["dim_jp"]
    prof.baseline_confidence = scored["confidence"]
    prof.baseline_source = "assessment"
    prof.baseline_type_label = scored["baseline_type_label"]
    prof.assessment_completed_at = datetime.now(timezone.utc)
    prof.assessment_answers_json = scored["valid_answers"]

    if apply_suggested_prefs:
        merged = dict(prof.declared_prefs_json or {})
        merged.update(scored["suggested_prefs"])
        prof.declared_prefs_json = merged

    for dim_key, new_val in scored["scores"].items():
        old_val = old_dims[dim_key]
        db.add(
            PersonalityScoreHistory(
                user_id=user_id,
                profile_version=prof.version,
                dimension_level="baseline",
                dimension_key=dim_key,
                old_score=old_val,
                new_score=new_val,
                delta=round(new_val - old_val, 2),
                alpha=1.0,
                source="assessment",
                reason=f"Optional non-clinical assessment ({scored['answered_count']}/{scored['total_questions']} answered)",
            )
        )
    record_audit(
        db,
        action="personality_assessment_saved",
        target_type="personality_profile",
        target_id=prof.id,
        actor_user_id=user_id,
        details={"answered_count": scored["answered_count"], "confidence": scored["confidence"]},
    )
    db.flush()
    return prof, scored


def apply_observations_idempotent(
    db: Session,
    *,
    user_id: str,
    room_id: Optional[str],
    conversation_id: Optional[str],
    source_message_id: Optional[str],
    room_type: str,
    signals: List[EvidenceSignal],
    message_weight: float,
    consent_snapshot: bool,
) -> int:
    """
    Persists BehaviourObservations idempotently and applies conservative EMA updates.
    Returns count of NEW observations actually recorded (0 if duplicate or skipped).
    """
    if not signals or message_weight <= 0.0:
        return 0
    settings = get_settings()
    prof = get_or_create_profile(db, user_id)
    beh_map = dict(prof.behavioral_scores_json or {})
    new_count = 0
    bumped_version = False

    for sig in signals:
        if not is_allowed_dimension_key(sig.signal_key):
            continue
        if sig.dimension_level == "behavioral" and sig.signal_key not in BEHAVIORAL_KEYS:
            continue
        if sig.dimension_level == "baseline" and sig.signal_key not in BASELINE_DIMENSION_KEYS:
            continue

        # Idempotency check BEFORE insert (works reliably on both SQLite & PostgreSQL)
        if source_message_id:
            exists = (
                db.query(BehaviourObservation.id)
                .filter(
                    BehaviourObservation.user_id == user_id,
                    BehaviourObservation.source_message_id == source_message_id,
                    BehaviourObservation.signal_key == sig.signal_key,
                )
                .first()
            )
            if exists:
                continue

        if sig.dimension_level == "baseline":
            # Extremely conservative gradual update on baseline dimensions
            old_val = float(getattr(prof, sig.signal_key, 50.0))
            alpha = round(settings.PERSONALITY_EMA_ALPHA_BASELINE * sig.confidence * message_weight, 4)
            new_val = ema_update(old_val, sig.evidence_value, alpha)
            # Only update baseline label once confidence is sufficient
            if prof.baseline_source == "unset":
                prof.baseline_source = "gradual"
                prof.baseline_confidence = min(0.40, round(prof.baseline_confidence + 0.03, 3))
            setattr(prof, sig.signal_key, new_val)
            prof.baseline_type_label = compute_derived_type_label(
                prof.dim_ei, prof.dim_sn, prof.dim_tf, prof.dim_jp, prof.baseline_confidence
            )
        else:
            updated_entry, old_val, new_val, alpha = apply_behavioral_signal(
                beh_map.get(sig.signal_key),
                evidence_value=sig.evidence_value,
                signal_confidence=sig.confidence,
                base_alpha=settings.PERSONALITY_EMA_ALPHA_BEHAVIORAL,
                message_weight=message_weight,
                is_user_override=(sig.source == "user_override"),
            )
            beh_map[sig.signal_key] = updated_entry

        obs = BehaviourObservation(
            user_id=user_id,
            room_id=room_id,
            conversation_id=conversation_id,
            source_message_id=source_message_id,
            source=sig.source,
            signal_key=sig.signal_key,
            evidence_value=round(clamp(sig.evidence_value), 2),
            confidence=round(max(0.0, min(1.0, sig.confidence)), 3),
            alpha_applied=alpha,
            consent_snapshot=consent_snapshot,
            room_type=room_type,
            note=sig.note[:500],
        )
        try:
            with db.begin_nested():
                db.add(obs)
                db.flush()
        except IntegrityError:
            # Concurrent duplicate insert caught cleanly by UNIQUE constraint
            continue

        new_count += 1
        if abs(new_val - old_val) >= 0.01:
            if not bumped_version:
                prof.version = int(prof.version or 1) + 1
                bumped_version = True
            db.add(
                PersonalityScoreHistory(
                    user_id=user_id,
                    profile_version=prof.version,
                    dimension_level=sig.dimension_level,
                    dimension_key=sig.signal_key,
                    old_score=old_val,
                    new_score=new_val,
                    delta=round(new_val - old_val, 2),
                    alpha=alpha,
                    source="behavioral_learning" if sig.source == "message" else sig.source,
                    reason=sig.note or f"Evidence={sig.evidence_value} (w={message_weight:.2f})",
                    observation_id=obs.id,
                )
            )

    if new_count > 0:
        prof.behavioral_scores_json = beh_map
        prof.last_observation_at = datetime.now(timezone.utc)
        db.flush()
    return new_count


def override_inferred_dimension(
    db: Session,
    *,
    user_id: str,
    dimension_key: str,
    new_score: float,
    reason: str = "User explicitly corrected preference",
) -> PersonalityProfile:
    if dimension_key not in BEHAVIORAL_KEYS and dimension_key not in BASELINE_DIMENSION_KEYS:
        raise ValueError(f"Unsupported dimension key: {dimension_key}")
    prof = get_or_create_profile(db, user_id)
    prof.version = int(prof.version or 1) + 1

    if dimension_key in BASELINE_DIMENSION_KEYS:
        old_val = float(getattr(prof, dimension_key, 50.0))
        clamped = round(clamp(new_score), 2)
        setattr(prof, dimension_key, clamped)
        prof.baseline_source = "explicit"
        prof.baseline_confidence = max(prof.baseline_confidence, 0.70)
        prof.baseline_type_label = compute_derived_type_label(
            prof.dim_ei, prof.dim_sn, prof.dim_tf, prof.dim_jp, prof.baseline_confidence
        )
        level = "baseline"
    else:
        beh_map = dict(prof.behavioral_scores_json or {})
        updated_entry, old_val, clamped, _ = apply_behavioral_signal(
            beh_map.get(dimension_key),
            evidence_value=new_score,
            signal_confidence=1.0,
            base_alpha=1.0,
            message_weight=1.0,
            is_user_override=True,
        )
        beh_map[dimension_key] = updated_entry
        prof.behavioral_scores_json = beh_map
        level = "behavioral"

    db.add(
        PersonalityScoreHistory(
            user_id=user_id,
            profile_version=prof.version,
            dimension_level=level,
            dimension_key=dimension_key,
            old_score=old_val,
            new_score=clamped,
            delta=round(clamped - old_val, 2),
            alpha=1.0,
            source="user_correction",
            reason=reason,
        )
    )
    record_audit(
        db,
        action="personality_dimension_overridden",
        target_type="personality_profile",
        target_id=prof.id,
        actor_user_id=user_id,
        details={"dimension_key": dimension_key, "new_score": clamped},
    )
    db.flush()
    return prof


def reset_inferred_patterns(db: Session, *, user_id: str, include_baseline: bool = False) -> PersonalityProfile:
    prof = get_or_create_profile(db, user_id)
    prof.version = int(prof.version or 1) + 1
    had_beh = bool(prof.behavioral_scores_json)
    prof.behavioral_scores_json = {}
    prof.last_observation_at = None

    # Delete stored behavioural observations for this user (user right to reset/forget)
    db.query(BehaviourObservation).filter(BehaviourObservation.user_id == user_id).delete(synchronize_session=False)
    # Clear temporary conversation states
    db.query(ConversationState).filter(ConversationState.user_id == user_id).delete(synchronize_session=False)

    if had_beh:
        db.add(
            PersonalityScoreHistory(
                user_id=user_id,
                profile_version=prof.version,
                dimension_level="behavioral",
                dimension_key="ALL_INFERRED",
                old_score=0.0,
                new_score=0.0,
                delta=0.0,
                alpha=1.0,
                source="reset",
                reason="User reset all inferred behavioural patterns and observations.",
            )
        )

    if include_baseline:
        prof.dim_ei = 50.0
        prof.dim_sn = 50.0
        prof.dim_tf = 50.0
        prof.dim_jp = 50.0
        prof.baseline_confidence = 0.0
        prof.baseline_source = "unset"
        prof.baseline_type_label = ""
        prof.assessment_completed_at = None
        prof.assessment_answers_json = {}
        db.add(
            PersonalityScoreHistory(
                user_id=user_id,
                profile_version=prof.version,
                dimension_level="baseline",
                dimension_key="ALL_BASELINE",
                old_score=0.0,
                new_score=50.0,
                delta=0.0,
                alpha=1.0,
                source="reset",
                reason="User reset baseline assessment scores.",
            )
        )

    record_audit(
        db,
        action="personality_profile_reset",
        target_type="personality_profile",
        target_id=prof.id,
        actor_user_id=user_id,
        details={"include_baseline": include_baseline},
    )
    db.flush()
    return prof
