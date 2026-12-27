from datetime import datetime, timedelta, timezone
import logging
from typing import Optional
import uuid
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import case, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai_harmony.providers import provider_router
from app.api.auth import purge_expired_pending_registrations
from app.api.deps import (
    check_login_lockout,
    check_login_rate_limit,
    check_register_rate_limit,
    get_current_user,
)
from app.core.audit import record_audit
from app.core.config import get_settings
from app.core.database import get_db
from app.core.mailer import (
    record_email_audit,
    render_transactional_html,
    send_transactional_email_detailed,
)
from app.core.security import (
    create_access_token,
    dummy_verify_password,
    generate_secure_token,
    hash_password,
    hash_token,
    login_lockout,
    verify_password,
)
from app.core.websocket import ws_manager
from app.models.bridge import BridgeSession
from app.models.harmony import AIIntervention, AuditLog, Notification, SafetyReport
from app.models.messaging import Message, Room, RoomParticipant
from app.models.user import AdminInvite, AuthToken, PendingRegistration, Profile, User, UserPreference
from app.schemas.auth import TokenResponse

router = APIRouter(prefix="/api/admin", tags=["Admin Monitoring"])
logger = logging.getLogger("konect.admin")
settings = get_settings()


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    if not current_user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access required.",
        )
    return current_user


class AdminUserUpdate(BaseModel):
    is_active: Optional[bool] = None
    revoke_admin: Optional[bool] = None


class AdminInviteCreate(BaseModel):
    email: EmailStr
    name: str = ""


class AdminOnboardRegister(BaseModel):
    email: EmailStr
    name: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)
    website_url: Optional[str] = Field(None, max_length=255)  # Honeypot trap for bots


class AdminOnboardVerify(BaseModel):
    token: str = Field(..., min_length=8)


class AdminLoginRequest(BaseModel):
    email: EmailStr
    password: str


class AdminSafetyUpdate(BaseModel):
    status: str
    resolution_notes: str = ""


class AdminRoomFreeze(BaseModel):
    is_frozen_for_safety: bool


@router.post("/login", response_model=TokenResponse)
def admin_login(payload: AdminLoginRequest, request: Request, db: Session = Depends(get_db)):
    """
    Strict Administrator Portal login: accepts ONLY Email + Password (no username)
    and strictly locks out standard non-admin users even with valid credentials.
    """
    check_login_rate_limit(request)
    email = payload.email.lower().strip()
    lock_key = check_login_lockout("admin", email)

    user = db.query(User).filter(User.email == email, User.is_deleted.is_(False)).first()
    if not user:
        pending = (
            db.query(PendingRegistration)
            .filter(PendingRegistration.email == email, PendingRegistration.is_admin_candidate.is_(True))
            .first()
        )
        now = datetime.now(timezone.utc)
        if pending:
            exp = pending.expires_at.replace(tzinfo=timezone.utc) if pending.expires_at.tzinfo is None else pending.expires_at
            if exp >= now and verify_password(payload.password, pending.password_hash):
                login_lockout.record_success(lock_key)
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Please verify your email token first before admin approval.",
                )
        else:
            dummy_verify_password(payload.password)

        locked, retry_after = login_lockout.record_failure(lock_key)
        record_audit(
            db,
            action="admin_login_failed",
            target_type="user",
            target_id=email,
            outcome="denied",
            ip_address=request.client.host if request.client else "",
        )
        db.commit()
        if locked:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many failed sign-in attempts. Please wait a few minutes and try again.",
                headers={"Retry-After": str(retry_after)},
            )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Wrong credentials.")

    if not verify_password(payload.password, user.password_hash):
        locked, retry_after = login_lockout.record_failure(lock_key)
        record_audit(
            db,
            action="admin_login_failed",
            target_type="user",
            target_id=email,
            outcome="denied",
            ip_address=request.client.host if request.client else "",
        )
        db.commit()
        if locked:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many failed sign-in attempts. Please wait a few minutes and try again.",
                headers={"Retry-After": str(retry_after)},
            )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Wrong credentials.")

    if not user.is_admin:
        pending_adm = (
            db.query(AdminInvite)
            .filter(AdminInvite.email == user.email, AdminInvite.status.in_(["pending_verification", "pending_approval"]))
            .first()
        )
        if pending_adm:
            login_lockout.record_success(lock_key)
            detail_msg = (
                "Please verify your email token first before admin approval."
                if pending_adm.status == "pending_verification" or not user.is_verified
                else "Your admin onboarding is verified and waiting for an existing administrator to approve it."
            )
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail_msg)

        login_lockout.record_failure(lock_key)
        record_audit(
            db,
            action="admin_login_denied_normal_user",
            target_type="user",
            target_id=user.id,
            actor_user_id=user.id,
            outcome="denied",
            ip_address=request.client.host if request.client else "",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access locked: Standard user credentials are not permitted on the Administrator portal.",
        )

    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrator account is deactivated.")
    if not user.is_verified:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Email verification required before signing in.")

    login_lockout.record_success(lock_key)
    user.last_seen_at = datetime.now(timezone.utc)
    token = create_access_token(subject=user.id, token_version=user.token_version)
    record_audit(
        db,
        action="admin_login_success",
        target_type="user",
        target_id=user.id,
        actor_user_id=user.id,
        ip_address=request.client.host if request.client else "",
    )
    db.commit()

    return TokenResponse(
        access_token=token,
        expires_in_minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES,
        user_id=user.id,
        username="",
        is_verified=user.is_verified,
        onboarding_completed=True,
    )


@router.get("/overview")
def admin_overview(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    total_users = (
        db.query(User)
        .filter(User.is_deleted.is_(False), User.is_admin.is_(False), User.is_verified.is_(True))
        .count()
    )
    total_admins = (
        db.query(User)
        .filter(User.is_deleted.is_(False), User.is_admin.is_(True), User.is_verified.is_(True))
        .count()
    )
    online_count = len(ws_manager.get_online_user_ids())

    total_rooms = db.query(Room).count()
    shared_bridges = db.query(BridgeSession).count()
    active_bridges = db.query(BridgeSession).filter(BridgeSession.status == "active_shared").count()
    terminated_bridges = db.query(BridgeSession).filter(BridgeSession.status.in_(["terminated", "concluded"])).count()
    frozen_rooms = db.query(Room).filter(Room.is_frozen_for_safety.is_(True)).count()

    total_messages = db.query(Message).count()
    total_interventions, spoken_ai, silent_ai, avg_latency_raw, total_tokens = (
        db.query(
            func.count(AIIntervention.id),
            func.coalesce(func.sum(case((AIIntervention.decision_type.in_(["RESPOND", "SUGGEST"]), 1), else_=0)), 0),
            func.coalesce(func.sum(case((AIIntervention.decision_type.in_(["SILENCE", "WAIT"]), 1), else_=0)), 0),
            func.avg(AIIntervention.latency_ms),
            func.coalesce(func.sum(AIIntervention.token_count), 0),
        ).one()
    )
    open_reports = db.query(SafetyReport).filter(SafetyReport.status.in_(["open", "escalated", "reviewing"])).count()
    pending_admin_approvals = db.query(AdminInvite).filter(AdminInvite.status == "pending_approval").count()

    avg_latency_ms = int(avg_latency_raw) if avg_latency_raw is not None else 0
    provider_stat = provider_router.status_snapshot()

    return {
        "users": {
            "total": total_users,
            "total_admins": total_admins,
            "pending_admin_approvals": pending_admin_approvals,
            "online_now": online_count,
        },
        "conversations": {
            "total_rooms": total_rooms,
            "total_bridges": shared_bridges,
            "active_bridges": active_bridges,
            "terminated_bridges": terminated_bridges,
            "frozen_rooms": frozen_rooms,
            "total_messages": total_messages,
        },
        "ai_harmony": {
            "total_evaluations": int(total_interventions or 0),
            "spoken_interventions": int(spoken_ai or 0),
            "deliberate_silences": int(silent_ai or 0),
            "avg_latency_ms": avg_latency_ms,
            "total_tokens": int(total_tokens or 0),
            "provider": provider_stat,
        },
        "safety": {
            "open_reports": open_reports,
        },
    }


@router.get("/users")
def admin_list_users(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    users = (
        db.query(User)
        .filter(User.is_deleted.is_(False), User.is_verified.is_(True))
        .order_by(User.created_at.desc())
        .limit(100)
        .all()
    )
    out = []
    for u in users:
        prof = db.query(Profile).filter(Profile.user_id == u.id).first()
        msg_count = db.query(Message).filter(Message.sender_user_id == u.id).count()
        room_count = db.query(RoomParticipant).filter(RoomParticipant.user_id == u.id).count()
        out.append({
            "id": u.id,
            "email": u.email,
            "username": None if u.is_admin else u.username,
            "display_name": prof.display_name if prof else (u.email if u.is_admin else u.username),
            "is_active": u.is_active,
            "is_verified": u.is_verified,
            "is_admin": u.is_admin,
            "is_root_admin": u.is_root_admin,
            "online": ws_manager.is_user_online(u.id),
            "message_count": msg_count,
            "room_count": room_count,
            "last_seen_at": u.last_seen_at,
            "created_at": u.created_at,
        })
    return out


@router.patch("/users/{user_id}")
def admin_update_user(
    user_id: str,
    payload: AdminUserUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    target = db.query(User).filter(User.id == user_id, User.is_deleted.is_(False)).first()
    if not target:
        raise HTTPException(status_code=404, detail="User not found.")
    if target.is_root_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Root administrator account cannot be suspended, edited, or revoked.",
        )

    if payload.is_active is not None:
        target.is_active = payload.is_active
        if not payload.is_active:
            target.token_version += 1
    if payload.revoke_admin:
        target.is_admin = False
        target.token_version += 1

    record_audit(
        db,
        action="admin_updated_user",
        target_type="user",
        target_id=target.id,
        actor_user_id=admin.id,
        details=payload.model_dump(exclude_none=True),
    )
    db.commit()
    return {"id": target.id, "is_active": target.is_active, "is_admin": target.is_admin}


@router.get("/admin-invites")
def list_admin_invites(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.query(AdminInvite).order_by(AdminInvite.created_at.desc()).all()
    out = []
    for inv in rows:
        cand = db.query(User).filter(User.id == inv.candidate_user_id).first() if inv.candidate_user_id else None
        prof = db.query(Profile).filter(Profile.user_id == cand.id).first() if cand else None
        out.append({
            "id": inv.id,
            "email": inv.email,
            "candidate_name": inv.candidate_name or (prof.display_name if prof else ""),
            "status": inv.status,
            "candidate_user_id": inv.candidate_user_id,
            "candidate_verified": cand.is_verified if cand else False,
            "cooldown_until": inv.cooldown_until,
            "created_at": inv.created_at,
            "updated_at": inv.updated_at,
        })
    return out


def _check_admin_cooldown(db: Session, email: str) -> None:
    now = datetime.now(timezone.utc)
    cancelled = (
        db.query(AdminInvite)
        .filter(AdminInvite.email == email, AdminInvite.status == "cancelled", AdminInvite.cooldown_until.isnot(None))
        .order_by(AdminInvite.updated_at.desc())
        .first()
    )
    if cancelled and cancelled.cooldown_until:
        cd = cancelled.cooldown_until.replace(tzinfo=timezone.utc) if cancelled.cooldown_until.tzinfo is None else cancelled.cooldown_until
        if cd > now:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"This email's admin onboarding was cancelled. You cannot reuse this email for 10 days (until {cd.strftime('%Y-%m-%d %H:%M UTC')}).",
            )


@router.post("/onboard/register", status_code=status.HTTP_201_CREATED)
def admin_onboard_register(payload: AdminOnboardRegister, request: Request, db: Session = Depends(get_db)):
    """
    Admin-end candidate registration: stages ONLY in pending_registrations until email token is verified.
    No User/Profile/Preference/AdminInvite row is created for unverified spam submissions.
    """
    email = payload.email.lower().strip()
    name = payload.name.strip()
    check_register_rate_limit(request, email)

    # Silent honeypot rejection for bots (zero DB writes, zero email quota spent)
    if (payload.website_url or "").strip():
        logger.info("Blocked bot admin onboarding attempt via honeypot field.")
        return {
            "invite_id": str(uuid.uuid4()),
            "email": email,
            "name": name,
            "status": "pending_verification",
            "verification_token_preview": None,
            "message": "Verification token sent. Verify your email to notify administrators for approval.",
        }

    purge_expired_pending_registrations(db)

    if email == settings.ROOT_ADMIN_EMAIL.lower().strip():
        raise HTTPException(status_code=403, detail="Root administrator email cannot be re-registered.")

    _check_admin_cooldown(db, email)

    existing_user = db.query(User).filter(User.email == email, User.is_deleted.is_(False)).first()
    if existing_user:
        if existing_user.is_admin:
            raise HTTPException(status_code=409, detail="This email already belongs to an administrator.")
        raise HTTPException(
            status_code=409,
            detail="Please use another email. This email is already registered as a user account.",
        )

    current_settings = get_settings()
    now = datetime.now(timezone.utc)
    raw_token = generate_secure_token()
    token_hash = hash_token(raw_token)
    pw_hash = hash_password(payload.password)
    expires_at = now + timedelta(hours=current_settings.PENDING_REGISTRATION_EXPIRE_HOURS)

    existing_pending = db.query(PendingRegistration).filter(PendingRegistration.email == email).first()
    if existing_pending:
        existing_pending.username = None
        existing_pending.display_name = name
        existing_pending.password_hash = pw_hash
        existing_pending.is_admin_candidate = True
        existing_pending.token_hash = token_hash
        existing_pending.expires_at = expires_at
        pending = existing_pending
    else:
        pending = PendingRegistration(
            email=email,
            username=None,
            display_name=name,
            password_hash=pw_hash,
            is_admin_candidate=True,
            token_hash=token_hash,
            expires_at=expires_at,
        )
        db.add(pending)

    try:
        db.commit()
        db.refresh(pending)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="An onboarding request for this email is already in progress.")

    existing_inv = (
        db.query(AdminInvite)
        .filter(AdminInvite.email == email, AdminInvite.status.in_(["pending_registration", "pending_verification"]))
        .first()
    )
    invite_id = existing_inv.id if existing_inv else pending.id

    verify_url = f"{current_settings.FRONTEND_URL.rstrip('/')}/admin?admin_verify={raw_token}"
    html_body = render_transactional_html(
        greeting=f"Hi {name},",
        intro="Confirm your email address to submit your Konect.US Administrator onboarding request for approval.",
        action_label="Verify Admin Email",
        action_url=verify_url,
        code_label="Or enter this verification token:",
        code_value=raw_token,
        footer_note="After email verification, an existing administrator will approve or cancel your onboarding.",
    )
    sent_email = False
    try:
        email_res = send_transactional_email_detailed(
            email,
            "Verify your email for Konect.US Admin Onboarding",
            f"Hi {name},\n\nVerify your email for Konect.US Admin Onboarding:\n{verify_url}\n\nToken: {raw_token}",
            html_body=html_body,
            category="admin_onboard_verify",
            idempotency_key=f"adm-verify-{token_hash[:24]}",
        )
        sent_email = email_res.accepted
        record_email_audit(db, category="admin_onboard_verify", result=email_res, actor_user_id=None)
    except Exception as exc:
        logger.error("Unexpected error sending admin onboarding verification email: %s", type(exc).__name__)
        sent_email = False

    return {
        "invite_id": invite_id,
        "email": email,
        "name": name,
        "status": "pending_verification",
        "verification_token_preview": raw_token if (not sent_email and not current_settings.is_production and current_settings.APP_ENV == "development") else None,
        "message": "Verification token sent. Verify your email to notify administrators for approval.",
    }


@router.post("/onboard/verify")
async def admin_onboard_verify(payload: AdminOnboardVerify, request: Request, db: Session = Depends(get_db)):
    from app.api.auth import verify_email
    from app.schemas.auth import VerifyEmailRequest

    return await verify_email(VerifyEmailRequest(token=payload.token), request=request, db=db)


@router.post("/admin-invites", status_code=status.HTTP_201_CREATED)
def create_admin_invite(
    payload: AdminInviteCreate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    email = payload.email.lower().strip()
    if email == settings.ROOT_ADMIN_EMAIL.lower().strip():
        raise HTTPException(status_code=409, detail="Root administrator email already has access.")

    _check_admin_cooldown(db, email)

    existing_user = db.query(User).filter(User.email == email, User.is_deleted.is_(False)).first()
    if existing_user and existing_user.is_admin:
        raise HTTPException(status_code=409, detail="This email already belongs to an administrator.")
    if existing_user and not existing_user.is_admin:
        raise HTTPException(
            status_code=409,
            detail="Please use another email. Standard user accounts cannot be converted into admin accounts.",
        )

    existing_inv = (
        db.query(AdminInvite)
        .filter(AdminInvite.email == email, AdminInvite.status.in_(["pending_registration", "pending_verification", "pending_approval"]))
        .first()
    )
    if existing_inv:
        raise HTTPException(status_code=409, detail="An active admin onboarding already exists for this email.")

    inv = AdminInvite(
        email=email,
        candidate_name=payload.name.strip(),
        invited_by_admin_id=admin.id,
        status="pending_registration",
    )
    db.add(inv)
    record_audit(
        db,
        action="admin_invite_created",
        target_type="admin_invite",
        target_id=email,
        actor_user_id=admin.id,
    )
    db.commit()
    db.refresh(inv)

    current_settings = get_settings()
    register_url = f"{current_settings.FRONTEND_URL.rstrip('/')}/admin?mode=register"
    html_body = render_transactional_html(
        greeting=f"Hello{(' ' + payload.name.strip()) if payload.name.strip() else ''},",
        intro=(
            "You have been invited to onboard as a Konect.US Administrator. Register at the Admin Onboarding portal "
            "using your email, name, and password, and verify your email token. Once verified, an administrator will "
            "approve your access."
        ),
        action_label="Open Admin Onboarding",
        action_url=register_url,
        code_label="Invited Admin Email:",
        code_value=email,
        footer_note="If you were not expecting this invitation, you can ignore this message.",
    )
    try:
        email_res = send_transactional_email_detailed(
            email,
            "Konect.US Administrator Onboarding Invitation",
            f"You have been invited to onboard as a Konect.US Administrator.\nComplete registration with {email} at {register_url}.",
            html_body=html_body,
            category="admin_invite",
            idempotency_key=f"adm-invite-{inv.id}",
        )
        record_email_audit(db, category="admin_invite", result=email_res, actor_user_id=admin.id)
    except Exception as exc:
        logger.error("Unexpected error sending admin invite email: %s", type(exc).__name__)

    return {
        "id": inv.id,
        "email": inv.email,
        "candidate_name": inv.candidate_name,
        "status": inv.status,
        "message": "Admin invitation sent. Candidate must register with email/name/password and verify email before approval.",
    }


@router.post("/admin-invites/{invite_id}/approve")
def approve_admin_invite(
    invite_id: str,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    inv = db.query(AdminInvite).filter(AdminInvite.id == invite_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Admin invitation not found.")
    if inv.status == "approved":
        raise HTTPException(status_code=400, detail="Invitation already approved.")
    if inv.status == "cancelled":
        raise HTTPException(status_code=400, detail="Onboarding was cancelled.")

    candidate = db.query(User).filter(User.email == inv.email, User.is_deleted.is_(False)).first()
    if not candidate:
        raise HTTPException(status_code=400, detail="Candidate has not registered yet.")
    if not candidate.is_verified:
        raise HTTPException(status_code=400, detail="Candidate must verify their email token before admin approval.")

    candidate.is_admin = True
    candidate.is_active = True
    candidate.onboarding_completed = True
    candidate.token_version += 1
    inv.candidate_user_id = candidate.id
    inv.status = "approved"
    inv.approved_by_admin_id = admin.id

    record_audit(
        db,
        action="admin_invite_approved",
        target_type="user",
        target_id=candidate.id,
        actor_user_id=admin.id,
        details={"email": candidate.email},
    )
    db.commit()

    current_settings = get_settings()
    admin_portal_url = f"{current_settings.FRONTEND_URL.rstrip('/')}/admin"
    cand_greet = inv.candidate_name or candidate.email
    text_approved = (
        f"Hi {cand_greet},\n\n"
        f"Your Konect.US administrator onboarding has been approved. You can now sign in at:\n"
        f"{admin_portal_url}\n\n"
        f"Use your email and password on the Admin Portal."
    )
    html_approved = render_transactional_html(
        greeting=f"Hi {cand_greet},",
        intro="Your Konect.US administrator onboarding has been approved. You can now sign in using your email and password.",
        action_label="Open Admin Portal",
        action_url=admin_portal_url,
        footer_note="For security, administrator accounts are isolated from public messaging routes.",
    )
    try:
        email_res = send_transactional_email_detailed(
            candidate.email,
            "Konect.US Admin Access Approved",
            text_approved,
            html_body=html_approved,
            category="admin_approved",
            idempotency_key=f"adm-approved-{inv.id}",
        )
        record_email_audit(db, category="admin_approved", result=email_res, actor_user_id=admin.id)
    except Exception as exc:
        logger.error("Unexpected error sending admin approval email: %s", type(exc).__name__)

    return {"id": inv.id, "status": inv.status, "email": candidate.email, "is_admin": True}


@router.post("/admin-invites/{invite_id}/cancel")
@router.post("/admin-invites/{invite_id}/reject")
def cancel_admin_invite(
    invite_id: str,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    inv = db.query(AdminInvite).filter(AdminInvite.id == invite_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Admin onboarding record not found.")
    if inv.status == "approved":
        raise HTTPException(status_code=400, detail="Cannot cancel an already approved onboarding.")

    now = datetime.now(timezone.utc)
    inv.status = "cancelled"
    inv.cooldown_until = now + timedelta(days=10)

    # Remove unapproved inactive candidate account & any staged pending registration
    if inv.candidate_user_id:
        cand = db.query(User).filter(User.id == inv.candidate_user_id, User.is_admin.is_(False)).first()
        if cand:
            db.delete(cand)
        inv.candidate_user_id = None
    db.query(PendingRegistration).filter(PendingRegistration.email == inv.email).delete(synchronize_session=False)

    record_audit(
        db,
        action="admin_onboard_cancelled",
        target_type="admin_invite",
        target_id=inv.email,
        actor_user_id=admin.id,
        details={"cooldown_until": inv.cooldown_until.isoformat()},
    )
    db.commit()

    cand_greet = inv.candidate_name or inv.email
    text_cancelled = (
        f"Hi {cand_greet},\n\n"
        f"Your Konect.US administrator onboarding request was cancelled. "
        f"This email cannot be reused for administrator onboarding for the next 10 days."
    )
    html_cancelled = render_transactional_html(
        greeting=f"Hi {cand_greet},",
        intro="Your Konect.US administrator onboarding request was cancelled by an existing administrator.",
        footer_note="For security, this email address cannot be reused for onboarding for the next 10 days.",
    )
    try:
        email_res = send_transactional_email_detailed(
            inv.email,
            "Konect.US Admin Onboarding Cancelled",
            text_cancelled,
            html_body=html_cancelled,
            category="admin_cancelled",
            idempotency_key=f"adm-cancelled-{inv.id}",
        )
        record_email_audit(db, category="admin_cancelled", result=email_res, actor_user_id=admin.id)
    except Exception as exc:
        logger.error("Unexpected error sending admin cancellation email: %s", type(exc).__name__)

    return {
        "id": inv.id,
        "status": inv.status,
        "cooldown_until": inv.cooldown_until,
        "message": "Onboarding cancelled. Same email cannot be used for the next 10 days.",
    }


@router.get("/sessions")
def admin_list_sessions(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Returns operational room/session metadata only — private user reflections are NEVER exposed."""
    rooms = db.query(Room).order_by(Room.updated_at.desc()).limit(100).all()
    out = []
    for r in rooms:
        bridge = db.query(BridgeSession).filter(BridgeSession.room_id == r.id).first()
        msg_count = db.query(Message).filter(Message.room_id == r.id).count()
        parts = db.query(RoomParticipant).filter(RoomParticipant.room_id == r.id, RoomParticipant.left_at.is_(None)).all()
        names = []
        for p in parts:
            prof = db.query(Profile).filter(Profile.user_id == p.user_id).first()
            names.append(prof.display_name if prof else "User")
        out.append({
            "room_id": r.id,
            "room_type": r.room_type,
            "title": r.title,
            "bridge_id": bridge.id if bridge else None,
            "status": bridge.status if bridge else ("terminated" if (r.metadata_json or {}).get("terminated") else "active"),
            "mode": bridge.mode if bridge else "direct/reflect",
            "ai_enabled": r.ai_enabled,
            "is_frozen_for_safety": r.is_frozen_for_safety,
            "is_terminated": bool((r.metadata_json or {}).get("terminated", False)),
            "participant_names": names,
            "message_count": msg_count,
            "created_at": r.created_at,
            "updated_at": r.updated_at,
        })
    return out


@router.patch("/rooms/{room_id}/freeze")
def admin_toggle_room_freeze(
    room_id: str,
    payload: AdminRoomFreeze,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    room = db.query(Room).filter(Room.id == room_id).first()
    if not room:
        raise HTTPException(status_code=404, detail="Room not found.")
    room.is_frozen_for_safety = payload.is_frozen_for_safety
    bridge = db.query(BridgeSession).filter(BridgeSession.room_id == room.id).first()
    if bridge:
        bridge.safety_frozen = payload.is_frozen_for_safety
        if payload.is_frozen_for_safety:
            bridge.status = "escalated"
    record_audit(
        db,
        action="admin_room_freeze_toggled",
        target_type="room",
        target_id=room.id,
        actor_user_id=admin.id,
        details={"frozen": payload.is_frozen_for_safety},
    )
    db.commit()
    return {"room_id": room.id, "is_frozen_for_safety": room.is_frozen_for_safety}


@router.get("/safety-reports")
def admin_list_safety_reports(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.query(SafetyReport).order_by(SafetyReport.created_at.desc()).limit(100).all()
    return [
        {
            "id": r.id,
            "category": r.category,
            "severity": r.severity,
            "description": r.description,
            "status": r.status,
            "resolution_notes": r.resolution_notes,
            "room_id": r.room_id,
            "bridge_session_id": r.bridge_session_id,
            "created_at": r.created_at,
        }
        for r in rows
    ]


@router.patch("/safety-reports/{report_id}")
def admin_update_safety_report(
    report_id: str,
    payload: AdminSafetyUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    rep = db.query(SafetyReport).filter(SafetyReport.id == report_id).first()
    if not rep:
        raise HTTPException(status_code=404, detail="Report not found.")
    rep.status = payload.status
    rep.resolution_notes = payload.resolution_notes.strip()
    record_audit(
        db,
        action="admin_updated_safety_report",
        target_type="safety_report",
        target_id=rep.id,
        actor_user_id=admin.id,
        details={"status": rep.status},
    )
    db.commit()
    return {"id": rep.id, "status": rep.status, "resolution_notes": rep.resolution_notes}


@router.get("/audit-logs")
def admin_audit_logs(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(120).all()
    return [
        {
            "id": a.id,
            "actor_user_id": a.actor_user_id,
            "action": a.action,
            "target_type": a.target_type,
            "target_id": a.target_id,
            "outcome": a.outcome,
            "details": a.details,
            "created_at": a.created_at,
        }
        for a in rows
    ]


@router.get("/notifications")
def admin_list_notifications(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = (
        db.query(Notification)
        .filter(Notification.user_id == admin.id)
        .order_by(Notification.created_at.desc())
        .limit(50)
        .all()
    )
    return [
        {
            "id": n.id,
            "kind": n.kind,
            "title": n.title,
            "body": n.body,
            "link_url": n.link_url,
            "is_read": n.is_read,
            "created_at": n.created_at,
        }
        for n in rows
    ]


@router.post("/notifications/{notif_id}/read")
def admin_mark_notification_read(
    notif_id: str,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    n = db.query(Notification).filter(Notification.id == notif_id, Notification.user_id == admin.id).first()
    if not n:
        raise HTTPException(status_code=404, detail="Notification not found.")
    n.is_read = True
    db.commit()
    return {"id": n.id, "is_read": True}


@router.get("/email-diagnostics")
def admin_email_diagnostics(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    cfg = get_settings().validate_email_configuration()
    rows = (
        db.query(AuditLog)
        .filter(AuditLog.action.in_(["email_accepted", "email_delivery_failed", "resend_webhook_event"]))
        .order_by(AuditLog.created_at.desc())
        .limit(40)
        .all()
    )
    accepted_count = db.query(AuditLog).filter(AuditLog.action == "email_accepted").count()
    failed_count = db.query(AuditLog).filter(AuditLog.action == "email_delivery_failed").count()
    webhook_rows = db.query(AuditLog).filter(AuditLog.action == "resend_webhook_event").all()
    delivered_count = sum(1 for w in webhook_rows if (w.details or {}).get("event_type") == "email.delivered")
    bounced_count = sum(1 for w in webhook_rows if (w.details or {}).get("event_type") == "email.bounced")
    complained_count = sum(1 for w in webhook_rows if (w.details or {}).get("event_type") == "email.complained")

    return {
        "configuration": cfg,
        "summary": {
            "provider_accepted": accepted_count,
            "provider_failed": failed_count,
            "confirmed_delivered": delivered_count,
            "bounced": bounced_count,
            "complained": complained_count,
        },
        "recent_events": [
            {
                "id": r.id,
                "action": r.action,
                "target_id": r.target_id,
                "outcome": r.outcome,
                "details": r.details,
                "created_at": r.created_at,
            }
            for r in rows
        ],
    }
