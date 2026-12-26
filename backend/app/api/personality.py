from __future__ import annotations

from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.ai_harmony.personality.assessment import DIMENSION_META, get_assessment_payload
from app.ai_harmony.personality.engine import get_feature_flags_snapshot
from app.ai_harmony.personality.repository import (
    get_or_create_profile,
    get_user_personality_consents,
    override_inferred_dimension,
    reset_inferred_patterns,
    save_assessment_result,
)
from app.ai_harmony.personality.types import (
    BASELINE_DIMENSION_KEYS,
    BEHAVIORAL_KEYS,
    BEHAVIORAL_LABELS,
    NON_CLINICAL_DISCLAIMER,
)
from app.api.deps import get_current_user, require_non_admin_user
from app.core.audit import record_audit
from app.core.database import get_db
from app.models.personality import (
    BehaviourObservation,
    PersonalityProfile,
    PersonalityScoreHistory,
)
from app.models.user import User

router = APIRouter(
    prefix="/api/personality",
    tags=["Personality Engine V2"],
    dependencies=[Depends(require_non_admin_user)],
)


class AssessmentSubmitRequest(BaseModel):
    answers: Dict[str, int] = Field(..., description="Map of question id (e.g. ei_1) -> 1..5 Likert value")
    apply_suggested_prefs: bool = False


class DeclaredPreferencesUpdate(BaseModel):
    depth: Optional[str] = Field(None, pattern=r"^(concise|balanced|detailed)$")
    tone: Optional[str] = Field(None, pattern=r"^(warm_empathetic|balanced|direct_analytical)$")
    structure: Optional[str] = Field(None, pattern=r"^(flexible|balanced|structured)$")
    reasoning: Optional[str] = Field(None, pattern=r"^(examples|balanced|conceptual)$")
    personal_values: Optional[List[str]] = None
    decision_tendencies: Optional[Dict[str, str]] = None
    avoid_check_ins: Optional[bool] = None


class DimensionOverrideRequest(BaseModel):
    dimension_key: str
    new_score: float = Field(..., ge=0.0, le=100.0)
    reason: str = Field("User explicitly corrected preference", max_length=300)


def _serialize_profile(prof: PersonalityProfile, db: Session) -> Dict[str, Any]:
    history = (
        db.query(PersonalityScoreHistory)
        .filter(PersonalityScoreHistory.user_id == prof.user_id)
        .order_by(PersonalityScoreHistory.created_at.desc())
        .limit(25)
        .all()
    )
    consents = get_user_personality_consents(db, prof.user_id)

    baseline_dims = []
    for key in BASELINE_DIMENSION_KEYS:
        meta = DIMENSION_META[key]
        baseline_dims.append({
            "key": key,
            "score": round(float(getattr(prof, key, 50.0)), 1),
            "low_letter": meta["low_letter"],
            "high_letter": meta["high_letter"],
            "low_label": meta["low_label"],
            "high_label": meta["high_label"],
        })

    beh_raw = dict(prof.behavioral_scores_json or {})
    behavioral_items = []
    for key in BEHAVIORAL_KEYS:
        entry = beh_raw.get(key)
        labels = BEHAVIORAL_LABELS[key]
        if isinstance(entry, dict):
            behavioral_items.append({
                "key": key,
                "low_label": labels["low"],
                "high_label": labels["high"],
                "score": round(float(entry.get("score", 50.0)), 1),
                "confidence": round(float(entry.get("confidence", 0.0)), 3),
                "evidence_count": int(entry.get("evidence_count", 0)),
                "locked_by_user": bool(entry.get("locked_by_user", False)),
                "updated_at": entry.get("updated_at"),
            })
        else:
            behavioral_items.append({
                "key": key,
                "low_label": labels["low"],
                "high_label": labels["high"],
                "score": 50.0,
                "confidence": 0.0,
                "evidence_count": 0,
                "locked_by_user": False,
                "updated_at": None,
            })

    return {
        "disclaimer": NON_CLINICAL_DISCLAIMER,
        "feature_flags": get_feature_flags_snapshot(),
        "consents": consents,
        "version": prof.version,
        "baseline": {
            "source": prof.baseline_source,
            "confidence": round(float(prof.baseline_confidence or 0.0), 3),
            "type_label": prof.baseline_type_label,
            "assessment_completed_at": prof.assessment_completed_at,
            "dimensions": baseline_dims,
        },
        "declared_preferences": dict(prof.declared_prefs_json or {}),
        "personal_values": list(prof.personal_values_json or []),
        "decision_tendencies": dict(prof.decision_tendencies_json or {}),
        "inferred_behavioral_patterns": behavioral_items,
        "last_observation_at": prof.last_observation_at,
        "history": [
            {
                "id": h.id,
                "profile_version": h.profile_version,
                "dimension_level": h.dimension_level,
                "dimension_key": h.dimension_key,
                "old_score": h.old_score,
                "new_score": h.new_score,
                "delta": h.delta,
                "alpha": h.alpha,
                "source": h.source,
                "reason": h.reason,
                "created_at": h.created_at,
            }
            for h in history
        ],
    }


@router.get("/status")
def get_personality_status(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return {
        "feature_flags": get_feature_flags_snapshot(),
        "consents": get_user_personality_consents(db, current_user.id),
        "disclaimer": NON_CLINICAL_DISCLAIMER,
    }


@router.get("/assessment/questions")
def get_assessment_questions(current_user: User = Depends(get_current_user)):
    return get_assessment_payload()


@router.post("/assessment/submit")
def submit_assessment(
    payload: AssessmentSubmitRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not payload.answers:
        raise HTTPException(status_code=400, detail="Provide at least one answer to save your preferences.")
    prof, scored = save_assessment_result(
        db,
        user_id=current_user.id,
        answers=payload.answers,
        apply_suggested_prefs=payload.apply_suggested_prefs,
    )
    db.commit()
    db.refresh(prof)
    return {
        "scoring": {
            k: v for k, v in scored.items() if k != "valid_answers"
        },
        "profile": _serialize_profile(prof, db),
    }


@router.get("/profile")
def get_my_personality_profile(
    user_id: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Strictly isolated: rejects attempts to query another user's private personality profile with 403 + AuditLog.
    """
    if user_id and user_id != current_user.id:
        record_audit(
            db,
            action="personality_profile_exfiltration_attempt",
            target_type="personality_profile",
            target_id=user_id,
            actor_user_id=current_user.id,
            outcome="denied",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Privacy violation blocked: you cannot view another participant's personality profile.",
        )
    prof = get_or_create_profile(db, current_user.id)
    db.commit()
    db.refresh(prof)
    return _serialize_profile(prof, db)


@router.patch("/preferences")
def update_declared_preferences(
    payload: DeclaredPreferencesUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    prof = get_or_create_profile(db, current_user.id)
    declared = dict(prof.declared_prefs_json or {})
    data = payload.model_dump(exclude_unset=True)

    for key in ("depth", "tone", "structure", "reasoning", "avoid_check_ins"):
        if key in data and data[key] is not None:
            declared[key] = data[key]
    prof.declared_prefs_json = declared

    if "personal_values" in data and data["personal_values"] is not None:
        prof.personal_values_json = [str(v).strip()[:80] for v in data["personal_values"] if str(v).strip()][:12]
    if "decision_tendencies" in data and data["decision_tendencies"] is not None:
        prof.decision_tendencies_json = {
            str(k)[:60]: str(v)[:120] for k, v in data["decision_tendencies"].items()
        }

    prof.version = int(prof.version or 1) + 1
    db.add(
        PersonalityScoreHistory(
            user_id=current_user.id,
            profile_version=prof.version,
            dimension_level="baseline",
            dimension_key="declared_preferences",
            old_score=0.0,
            new_score=0.0,
            delta=0.0,
            alpha=1.0,
            source="user_correction",
            reason="User updated explicit communication preferences or values.",
        )
    )
    record_audit(
        db,
        action="personality_preferences_updated",
        target_type="personality_profile",
        target_id=prof.id,
        actor_user_id=current_user.id,
    )
    db.commit()
    db.refresh(prof)
    return _serialize_profile(prof, db)


@router.post("/inferred/override")
def override_inferred(
    payload: DimensionOverrideRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        prof = override_inferred_dimension(
            db,
            user_id=current_user.id,
            dimension_key=payload.dimension_key,
            new_score=payload.new_score,
            reason=payload.reason,
        )
    except ValueError:
        raise HTTPException(status_code=400, detail="Please choose a valid preference setting.")
    db.commit()
    db.refresh(prof)
    return _serialize_profile(prof, db)


@router.post("/inferred/reset")
def reset_inferred(
    include_baseline: bool = Query(False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    prof = reset_inferred_patterns(db, user_id=current_user.id, include_baseline=include_baseline)
    db.commit()
    db.refresh(prof)
    return {
        "reset": True,
        "included_baseline": include_baseline,
        "profile": _serialize_profile(prof, db),
    }


@router.get("/observations")
def list_my_observations(
    limit: int = Query(40, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(BehaviourObservation)
        .filter(BehaviourObservation.user_id == current_user.id)
        .order_by(BehaviourObservation.created_at.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": r.id,
            "source": r.source,
            "signal_key": r.signal_key,
            "evidence_value": r.evidence_value,
            "confidence": r.confidence,
            "alpha_applied": r.alpha_applied,
            "room_type": r.room_type,
            "consent_snapshot": r.consent_snapshot,
            "note": r.note,
            "created_at": r.created_at,
        }
        for r in rows
    ]
