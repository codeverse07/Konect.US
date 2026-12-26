from typing import List
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.audit import record_audit
from app.core.database import get_db
from app.core.websocket import ws_manager
from app.models.user import ConsentRecord, Profile, User, UserPreference
from app.schemas.user import (
    ConsentOut,
    ConsentUpdateRequest,
    PreferencesOut,
    PreferencesUpdate,
    ProfileOut,
    ProfileUpdate,
    UserMeOut,
    UserSummaryOut,
)

router = APIRouter(prefix="/api/users", tags=["Users & Profiles"])


def _latest_consents(db: Session, user_id: str) -> List[ConsentRecord]:
    rows = (
        db.query(ConsentRecord)
        .filter(ConsentRecord.user_id == user_id)
        .order_by(ConsentRecord.created_at.desc())
        .all()
    )
    seen = set()
    latest = []
    for r in rows:
        key = (r.scope, r.context_ref)
        if key not in seen:
            seen.add(key)
            latest.append(r)
    return latest


@router.get("/me", response_model=UserMeOut)
def get_me(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = db.query(Profile).filter(Profile.user_id == current_user.id).first()
    prefs = db.query(UserPreference).filter(UserPreference.user_id == current_user.id).first()
    consents = _latest_consents(db, current_user.id)
    return UserMeOut(
        id=current_user.id,
        email=current_user.email,
        username=current_user.username,
        is_verified=current_user.is_verified,
        is_admin=current_user.is_admin,
        is_root_admin=current_user.is_root_admin,
        onboarding_completed=current_user.onboarding_completed,
        created_at=current_user.created_at,
        profile=ProfileOut.model_validate(profile),
        preferences=PreferencesOut.model_validate(prefs),
        consents=[ConsentOut.model_validate(c) for c in consents],
    )


@router.patch("/me/profile", response_model=ProfileOut)
def update_profile(
    payload: ProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.is_root_admin or current_user.is_admin:
        raise HTTPException(
            status_code=403,
            detail="Admin accounts cannot edit profile fields; only token-verified password reset is allowed.",
        )
    profile = db.query(Profile).filter(Profile.user_id == current_user.id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found.")
    data = payload.model_dump(exclude_unset=True)
    onboarding_completed = data.pop("onboarding_completed", None)
    for k, v in data.items():
        setattr(profile, k, v)
    if onboarding_completed is not None:
        current_user.onboarding_completed = onboarding_completed
    record_audit(db, action="profile_updated", target_type="profile", target_id=profile.id, actor_user_id=current_user.id)
    db.commit()
    db.refresh(profile)
    return ProfileOut.model_validate(profile)


@router.patch("/me/preferences", response_model=PreferencesOut)
def update_preferences(
    payload: PreferencesUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.is_root_admin or current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin accounts cannot edit user preferences.")
    prefs = db.query(UserPreference).filter(UserPreference.user_id == current_user.id).first()
    if not prefs:
        raise HTTPException(status_code=404, detail="Preferences not found.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(prefs, k, v)
    record_audit(db, action="preferences_updated", target_type="user_preference", target_id=prefs.id, actor_user_id=current_user.id)
    db.commit()
    db.refresh(prefs)
    return PreferencesOut.model_validate(prefs)


@router.post("/me/consents", response_model=ConsentOut)
def update_consent(
    payload: ConsentUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.is_root_admin or current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin accounts cannot modify user consent records.")
    rec = ConsentRecord(
        user_id=current_user.id,
        scope=payload.scope,
        granted=payload.granted,
        context_ref=payload.context_ref,
    )
    db.add(rec)
    record_audit(
        db,
        action="consent_recorded",
        target_type="consent_record",
        target_id=payload.scope,
        actor_user_id=current_user.id,
        details={"granted": payload.granted, "context_ref": payload.context_ref},
    )
    db.commit()
    db.refresh(rec)
    return ConsentOut.model_validate(rec)


@router.get("/search", response_model=List[UserSummaryOut])
def search_users(
    q: str = Query(..., min_length=1, max_length=64),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    term = f"%{q.lower().strip()}%"
    rows = (
        db.query(User, Profile, UserPreference)
        .join(Profile, Profile.user_id == User.id)
        .join(UserPreference, UserPreference.user_id == User.id)
        .filter(
            User.id != current_user.id,
            User.is_deleted.is_(False),
            User.is_active.is_(True),
            User.is_verified.is_(True),
            (User.username.ilike(term) | User.email.ilike(term) | Profile.display_name.ilike(term)),
        )
        .limit(15)
        .all()
    )
    return [
        UserSummaryOut(
            id=u.id,
            username=u.username,
            display_name=p.display_name,
            avatar_url=p.avatar_url,
            avatar_color=p.avatar_color,
            online=bool(pref.show_online_status and ws_manager.is_user_online(u.id)),
        )
        for u, p, pref in rows
    ]
