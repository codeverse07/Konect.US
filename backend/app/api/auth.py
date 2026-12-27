import asyncio
from datetime import datetime, timedelta, timezone
import logging
from typing import Any, Dict, List, Tuple
import uuid
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from starlette.concurrency import run_in_threadpool

from app.api.deps import (
    check_login_lockout,
    check_login_rate_limit,
    check_password_rate_limit,
    check_rate_limit,
    check_register_rate_limit,
    check_verify_rate_limit,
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
from app.core.websocket import ws_manager
from app.models.harmony import Notification
from app.core.security import (
    create_access_token,
    dummy_verify_password,
    generate_secure_token,
    hash_password,
    hash_token,
    login_lockout,
    verify_password,
)
from app.models.user import (
    AdminInvite,
    AuthToken,
    ConsentRecord,
    PendingRegistration,
    Profile,
    User,
    UserPreference,
)
from app.schemas.auth import (
    DeleteAccountRequest,
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    RegisterResponse,
    ResendVerificationRequest,
    ResetPasswordRequest,
    TokenResponse,
    VerifyEmailRequest,
)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])
logger = logging.getLogger("konect.auth")
settings = get_settings()


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def purge_expired_pending_registrations(db: Session) -> int:
    """Deletes expired staging registrations and stale auth tokens (>7d past expiry)."""
    now = datetime.now(timezone.utc)
    deleted = (
        db.query(PendingRegistration)
        .filter(PendingRegistration.expires_at < now)
        .delete(synchronize_session=False)
    )
    stale_token_cutoff = now - timedelta(days=7)
    db.query(AuthToken).filter(AuthToken.expires_at < stale_token_cutoff).delete(synchronize_session=False)
    if deleted:
        db.commit()
    return int(deleted or 0)


def _send_verification_email(
    db: Session,
    *,
    to_email: str,
    display_name: str,
    raw_token: str,
    token_hash: str,
    actor_user_id: str | None = None,
) -> bool:
    current_settings = get_settings()
    verify_url = f"{current_settings.FRONTEND_URL.rstrip('/')}/?verify={raw_token}"
    text_body = (
        f"Hi {display_name},\n\n"
        f"Thank you for creating your Konect.US account. Please confirm your email address using the link below:\n\n"
        f"{verify_url}\n\n"
        f"Or enter this verification code in the app:\n{raw_token}\n\n"
        f"This confirmation expires in {current_settings.PENDING_REGISTRATION_EXPIRE_HOURS} hours. "
        f"If you did not sign up for Konect.US, you can ignore this message."
    )
    html_body = render_transactional_html(
        greeting=f"Hi {display_name},",
        intro="Thank you for creating your Konect.US account. Please confirm your email address to activate your space.",
        action_label="Confirm Email Address",
        action_url=verify_url,
        code_label="Or copy and paste this verification code:",
        code_value=raw_token,
        footer_note=(
            f"This confirmation expires in {current_settings.PENDING_REGISTRATION_EXPIRE_HOURS} hours. "
            "If you did not sign up for Konect.US, you can safely ignore this email."
        ),
    )
    sent_email = False
    try:
        email_res = send_transactional_email_detailed(
            to_email,
            "Confirm your email for Konect.US",
            text_body,
            html_body=html_body,
            category="email_verification",
            idempotency_key=f"verify-{token_hash[:24]}",
        )
        sent_email = email_res.accepted
        record_email_audit(db, category="email_verification", result=email_res, actor_user_id=actor_user_id)
    except Exception as exc:
        logger.error("Unexpected error dispatching verification email: %s", type(exc).__name__)
        sent_email = False
    return sent_email


def _issue_and_send_verification(db: Session, *, user: User, display_name: str) -> tuple[bool, str]:
    now = datetime.now(timezone.utc)
    # Invalidate prior unused verification tokens for this user
    (
        db.query(AuthToken)
        .filter(
            AuthToken.user_id == user.id,
            AuthToken.token_type == "email_verify",
            AuthToken.used_at.is_(None),
        )
        .update({"used_at": now}, synchronize_session=False)
    )
    raw_token = generate_secure_token()
    token_hash = hash_token(raw_token)
    db.add(
        AuthToken(
            user_id=user.id,
            token_type="email_verify",
            token_hash=token_hash,
            expires_at=now + timedelta(hours=get_settings().PENDING_REGISTRATION_EXPIRE_HOURS),
        )
    )
    db.commit()

    sent_email = _send_verification_email(
        db,
        to_email=user.email,
        display_name=display_name,
        raw_token=raw_token,
        token_hash=token_hash,
        actor_user_id=user.id,
    )
    return sent_email, raw_token


_background_email_tasks: set[asyncio.Task] = set()


def _prepare_admin_pending_notifications(
    db: Session,
    *,
    inv: AdminInvite,
    candidate_user: User,
) -> Tuple[List[Tuple[str, Dict[str, Any]]], List[Dict[str, Any]]]:
    """Creates in-app notifications inside the current DB transaction and returns WS/email payloads to dispatch post-commit."""
    cand_name = inv.candidate_name or candidate_user.email
    current_settings = get_settings()
    admin_url = f"{current_settings.FRONTEND_URL.rstrip('/')}/admin"
    admins = (
        db.query(User)
        .filter(User.is_admin.is_(True), User.is_active.is_(True), User.is_deleted.is_(False))
        .all()
    )
    ws_events: List[Tuple[str, Dict[str, Any]]] = []
    email_jobs: List[Dict[str, Any]] = []
    for adm in admins:
        notif = Notification(
            user_id=adm.id,
            kind="invitation",
            title="Admin Onboarding Pending Approval",
            body=f"{cand_name} ({candidate_user.email}) verified their email and is awaiting admin approval.",
            link_url="/admin",
        )
        db.add(notif)
        ws_events.append(
            (
                adm.id,
                {
                    "type": "notification",
                    "kind": "invitation",
                    "title": notif.title,
                    "body": notif.body,
                    "admin_invite_id": inv.id,
                },
            )
        )
        adm_prof = db.query(Profile).filter(Profile.user_id == adm.id).first()
        adm_greet = adm_prof.display_name if adm_prof and adm_prof.display_name else "Administrator"
        email_jobs.append(
            {
                "to_email": adm.email,
                "adm_greet": adm_greet,
                "cand_name": cand_name,
                "candidate_email": candidate_user.email,
                "admin_url": admin_url,
                "inv_id": inv.id,
                "adm_id": adm.id,
                "candidate_user_id": candidate_user.id,
            }
        )
    return ws_events, email_jobs


def _send_admin_pending_emails_sync(bind, email_jobs: List[Dict[str, Any]]) -> None:
    """Runs blocking email delivery and audit logging in a worker thread with an isolated DB session."""
    if not email_jobs:
        return
    AuditSession = sessionmaker(autocommit=False, autoflush=False, bind=bind, future=True)
    audit_db = AuditSession()
    try:
        for job in email_jobs:
            text_notice = (
                f"Hi {job['adm_greet']},\n\n"
                f"{job['cand_name']} ({job['candidate_email']}) has verified their email address and is awaiting approval in the Konect.US Admin Console.\n\n"
                f"Review in Admin Console:\n{job['admin_url']}\n"
            )
            html_notice = render_transactional_html(
                greeting=f"Hi {job['adm_greet']},",
                intro=f"{job['cand_name']} ({job['candidate_email']}) has verified their email address and is ready in the Admin Console to be approved or cancelled.",
                action_label="Review in Admin Console",
                action_url=job["admin_url"],
                footer_note="You are receiving this notice because you are an active Konect.US Administrator.",
            )
            try:
                email_res = send_transactional_email_detailed(
                    job["to_email"],
                    "Konect.US: Admin Onboarding Ready for Approval",
                    text_notice,
                    html_body=html_notice,
                    category="admin_pending_notify",
                    idempotency_key=f"adm-pending-{job['inv_id']}-{job['adm_id']}",
                )
                record_email_audit(
                    audit_db,
                    category="admin_pending_notify",
                    result=email_res,
                    actor_user_id=job["candidate_user_id"],
                )
            except Exception as exc:
                audit_db.rollback()
                logger.error("Unexpected error sending admin onboarding alert: %s", type(exc).__name__)
    finally:
        audit_db.close()


def _schedule_admin_pending_emails(bind, email_jobs: List[Dict[str, Any]]) -> None:
    if not email_jobs:
        return

    async def _runner() -> None:
        try:
            await asyncio.to_thread(_send_admin_pending_emails_sync, bind, email_jobs)
        except Exception as exc:
            logger.error("Background admin notification dispatch failed: %s", type(exc).__name__)

    task = asyncio.create_task(_runner())
    _background_email_tasks.add(task)
    task.add_done_callback(_background_email_tasks.discard)


@router.post("/register", response_model=RegisterResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    username = payload.username.lower().strip()
    check_register_rate_limit(request, email)

    # Silent honeypot rejection for automated bots (zero DB writes, zero email quota spent)
    if (payload.website_url or "").strip():
        logger.info("Blocked bot registration attempt via honeypot field.")
        return RegisterResponse(
            user_id=str(uuid.uuid4()),
            email=email,
            username=username,
            is_verified=False,
            verification_token_preview=None,
            message="Account created. Check your email and verify your token before signing in.",
        )

    purge_expired_pending_registrations(db)

    # Block ANY admin email (root admin, existing admins, or admin onboarding/invite emails) from normal user registration
    is_admin_email = (
        email == settings.ROOT_ADMIN_EMAIL.lower().strip()
        or db.query(User).filter(User.email == email, User.is_admin.is_(True), User.is_deleted.is_(False)).first() is not None
        or db.query(AdminInvite).filter(AdminInvite.email == email).first() is not None
        or db.query(PendingRegistration)
        .filter(PendingRegistration.email == email, PendingRegistration.is_admin_candidate.is_(True))
        .first()
        is not None
    )
    if is_admin_email:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Please use another email. This email is not permitted for user registration.",
        )

    if db.query(User).filter((User.email == email) | (User.username == username)).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email or username is already registered.")

    # Reject if another unexpired pending signup already holds this username
    username_holder = (
        db.query(PendingRegistration)
        .filter(PendingRegistration.username == username, PendingRegistration.email != email)
        .first()
    )
    if username_holder:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email or username is already registered.")

    # Stage ONLY inside pending_registrations (never touches users/profiles/preferences/consents until verified!)
    current_settings = get_settings()
    now = datetime.now(timezone.utc)
    raw_token = generate_secure_token()
    token_hash = hash_token(raw_token)
    display_name = payload.display_name.strip()
    pw_hash = hash_password(payload.password)
    expires_at = now + timedelta(hours=current_settings.PENDING_REGISTRATION_EXPIRE_HOURS)

    existing_pending = db.query(PendingRegistration).filter(PendingRegistration.email == email).first()
    if existing_pending:
        # Overwrite existing unverified entry for this email and rotate token (prevents squatting & duplicates)
        existing_pending.username = username
        existing_pending.display_name = display_name
        existing_pending.password_hash = pw_hash
        existing_pending.token_hash = token_hash
        existing_pending.expires_at = expires_at
        pending = existing_pending
    else:
        pending = PendingRegistration(
            email=email,
            username=username,
            display_name=display_name,
            password_hash=pw_hash,
            is_admin_candidate=False,
            token_hash=token_hash,
            expires_at=expires_at,
        )
        db.add(pending)

    try:
        db.commit()
        db.refresh(pending)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email or username is already registered.")

    sent_email = _send_verification_email(
        db,
        to_email=email,
        display_name=display_name,
        raw_token=raw_token,
        token_hash=token_hash,
    )

    return RegisterResponse(
        user_id=pending.id,
        email=pending.email,
        username=pending.username or username,
        is_verified=False,
        verification_token_preview=raw_token if (not sent_email and not current_settings.is_production and current_settings.APP_ENV == "development") else None,
        message=(
            "Account created. Check your email and verify your token before signing in."
            if sent_email
            else "Account created. Verify your email token before signing in."
        ),
    )


@router.post("/resend-verification")
def resend_verification(payload: ResendVerificationRequest, request: Request, db: Session = Depends(get_db)):
    ident = payload.email_or_username.lower().strip()
    check_password_rate_limit(request, ident)
    purge_expired_pending_registrations(db)
    current_settings = get_settings()
    now = datetime.now(timezone.utc)
    preview = None

    pending = (
        db.query(PendingRegistration)
        .filter(
            ((PendingRegistration.email == ident) | (PendingRegistration.username == ident)),
            PendingRegistration.is_admin_candidate.is_(False),
        )
        .first()
    )
    if pending:
        raw_token = generate_secure_token()
        token_hash = hash_token(raw_token)
        pending.token_hash = token_hash
        pending.expires_at = now + timedelta(hours=current_settings.PENDING_REGISTRATION_EXPIRE_HOURS)
        db.commit()
        sent_email = _send_verification_email(
            db,
            to_email=pending.email,
            display_name=pending.display_name,
            raw_token=raw_token,
            token_hash=token_hash,
        )
        if not sent_email and not current_settings.is_production and current_settings.APP_ENV == "development":
            preview = raw_token
    else:
        # Legacy fallback for any pre-migration unverified User rows
        user = (
            db.query(User)
            .filter(
                ((User.email == ident) | (User.username == ident)),
                User.is_deleted.is_(False),
                User.is_active.is_(True),
                User.is_admin.is_(False),
            )
            .first()
        )
        if user and not user.is_verified:
            prof = db.query(Profile).filter(Profile.user_id == user.id).first()
            display_name = prof.display_name if prof and prof.display_name else user.username
            sent_email, raw_token = _issue_and_send_verification(db, user=user, display_name=display_name)
            if not sent_email and not current_settings.is_production and current_settings.APP_ENV == "development":
                preview = raw_token

    return {
        "message": "If your account is awaiting verification, a fresh verification email has been sent.",
        "verification_token_preview": preview,
    }


def _verify_email_db_work(
    raw_token: str,
    db: Session,
) -> Tuple[Dict[str, Any], List[Tuple[str, Dict[str, Any]]], List[Dict[str, Any]]]:
    thash = hash_token(raw_token.strip())
    now = datetime.now(timezone.utc)

    # 1. Primary path: staged PendingRegistration -> atomically promote into real verified User
    pending = db.query(PendingRegistration).filter(PendingRegistration.token_hash == thash).first()
    if pending:
        if _as_utc(pending.expires_at) < now:
            db.delete(pending)
            db.commit()
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Verification token has expired.")

        if pending.is_admin_candidate:
            existing_user = db.query(User).filter(User.email == pending.email, User.is_deleted.is_(False)).first()
            if existing_user:
                db.delete(pending)
                db.commit()
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Please use another email. This email is already registered.",
                )

            cancelled = (
                db.query(AdminInvite)
                .filter(AdminInvite.email == pending.email, AdminInvite.status == "cancelled", AdminInvite.cooldown_until.isnot(None))
                .order_by(AdminInvite.updated_at.desc())
                .first()
            )
            if cancelled and cancelled.cooldown_until and _as_utc(cancelled.cooldown_until) > now:
                db.delete(pending)
                db.commit()
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="This email's admin onboarding was cancelled and is currently in a cooldown period.",
                )

            candidate_user = User(
                email=pending.email,
                username=f"adm_{uuid.uuid4().hex[:10]}",
                password_hash=pending.password_hash,
                is_active=False,
                is_verified=True,
                is_admin=False,
                is_root_admin=False,
                onboarding_completed=True,
            )
            db.add(candidate_user)
            db.flush()
            db.add(Profile(user_id=candidate_user.id, display_name=pending.display_name))
            db.add(UserPreference(user_id=candidate_user.id, theme="dark"))

            inv = (
                db.query(AdminInvite)
                .filter(
                    AdminInvite.email == pending.email,
                    AdminInvite.status.in_(["pending_registration", "pending_verification"]),
                )
                .order_by(AdminInvite.created_at.desc())
                .first()
            )
            if inv:
                inv.candidate_name = pending.display_name
                inv.candidate_user_id = candidate_user.id
                inv.status = "pending_approval"
            else:
                inv = AdminInvite(
                    id=pending.id,
                    email=pending.email,
                    candidate_name=pending.display_name,
                    candidate_user_id=candidate_user.id,
                    status="pending_approval",
                )
                db.add(inv)
                db.flush()

            db.delete(pending)
            ws_events, email_jobs = _prepare_admin_pending_notifications(db, inv=inv, candidate_user=candidate_user)
            record_audit(
                db,
                action="admin_onboard_verified",
                target_type="admin_invite",
                target_id=candidate_user.email,
                actor_user_id=candidate_user.id,
            )
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Please use another email. This email is already registered.",
                )
            return (
                {
                    "verified": True,
                    "admin_pending_approval": True,
                    "message": "Email verified. Existing administrators have been notified to approve or cancel your onboarding.",
                },
                ws_events,
                email_jobs,
            )

        # Standard user promotion: check uniqueness & admin email guards before committing real User
        if (
            pending.email == settings.ROOT_ADMIN_EMAIL.lower().strip()
            or db.query(AdminInvite).filter(AdminInvite.email == pending.email).first() is not None
        ):
            db.delete(pending)
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Please use another email. This email is not permitted for user registration.",
            )

        if db.query(User).filter((User.email == pending.email) | (User.username == pending.username)).first():
            db.delete(pending)
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Email or username is already registered.",
            )

        user = User(
            email=pending.email,
            username=pending.username,
            password_hash=pending.password_hash,
            is_active=True,
            is_verified=True,
            is_admin=False,
            is_root_admin=False,
            onboarding_completed=False,
        )
        db.add(user)
        db.flush()
        db.add(Profile(user_id=user.id, display_name=pending.display_name))
        db.add(UserPreference(user_id=user.id))
        for scope in ("sanctuary_memory", "bridge_ai", "shared_insights"):
            db.add(ConsentRecord(user_id=user.id, scope=scope, granted=True))
        db.delete(pending)
        record_audit(db, action="user_registered", target_type="user", target_id=user.id, actor_user_id=user.id)
        record_audit(db, action="email_verified", target_type="user", target_id=user.id, actor_user_id=user.id)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Email or username is already registered.",
            )
        return (
            {
                "verified": True,
                "admin_pending_approval": False,
                "message": "Email verified successfully.",
            },
            [],
            [],
        )

    # 2. Legacy fallback: verify any pre-migration unverified User via AuthToken
    rec = (
        db.query(AuthToken)
        .filter(
            AuthToken.token_type == "email_verify",
            AuthToken.token_hash == thash,
            AuthToken.used_at.is_(None),
        )
        .first()
    )
    if not rec:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid verification token.")
    if _as_utc(rec.expires_at) < now:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Verification token has expired.")

    user = db.query(User).filter(User.id == rec.user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    user.is_verified = True
    rec.used_at = now

    pending_inv = (
        db.query(AdminInvite)
        .filter(
            AdminInvite.email == user.email,
            AdminInvite.status.in_(["pending_registration", "pending_verification"]),
        )
        .order_by(AdminInvite.created_at.desc())
        .first()
    )
    is_admin_candidate = False
    ws_events: List[Tuple[str, Dict[str, Any]]] = []
    email_jobs: List[Dict[str, Any]] = []
    if pending_inv:
        is_admin_candidate = True
        pending_inv.candidate_user_id = user.id
        pending_inv.status = "pending_approval"
        ws_events, email_jobs = _prepare_admin_pending_notifications(db, inv=pending_inv, candidate_user=user)

    record_audit(db, action="email_verified", target_type="user", target_id=user.id, actor_user_id=user.id)
    db.commit()
    return (
        {
            "verified": True,
            "admin_pending_approval": is_admin_candidate,
            "message": (
                "Email verified. Existing administrators have been notified to approve or cancel your onboarding."
                if is_admin_candidate
                else "Email verified successfully."
            ),
        },
        ws_events,
        email_jobs,
    )


@router.post("/verify-email")
async def verify_email(payload: VerifyEmailRequest, request: Request, db: Session = Depends(get_db)):
    check_verify_rate_limit(request)
    result, ws_events, email_jobs = await run_in_threadpool(_verify_email_db_work, payload.token, db)
    for adm_id, event in ws_events:
        await ws_manager.send_to_user(adm_id, event)
    _schedule_admin_pending_emails(db.get_bind(), email_jobs)
    return result


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    check_login_rate_limit(request)
    ident = payload.email_or_username.lower().strip()
    lock_key = check_login_lockout("user", ident)

    user = (
        db.query(User)
        .filter(((User.email == ident) | (User.username == ident)), User.is_deleted.is_(False))
        .first()
    )
    if not user:
        # Check staged PendingRegistration without leaking existence unless the password actually matches
        pending = (
            db.query(PendingRegistration)
            .filter(
                ((PendingRegistration.email == ident) | (PendingRegistration.username == ident)),
                PendingRegistration.is_admin_candidate.is_(False),
            )
            .first()
        )
        if pending and _as_utc(pending.expires_at) >= datetime.now(timezone.utc):
            if verify_password(payload.password, pending.password_hash):
                login_lockout.record_success(lock_key)
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Email verification required. Please verify your email token before signing in or onboarding.",
                )
        else:
            dummy_verify_password(payload.password)

        locked, retry_after = login_lockout.record_failure(lock_key)
        record_audit(
            db,
            action="login_failed",
            target_type="user",
            target_id=ident,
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
            action="login_failed",
            target_type="user",
            target_id=ident,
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

    # Strict portal isolation: Administrators & admin onboarding candidates CANNOT sign in on the normal user login page
    pending_adm = (
        db.query(AdminInvite)
        .filter(
            AdminInvite.email == user.email,
            AdminInvite.status.in_(["pending_registration", "pending_verification", "pending_approval"]),
        )
        .first()
    )
    if user.is_admin or pending_adm:
        login_lockout.record_failure(lock_key)
        record_audit(
            db,
            action="login_denied_admin_on_user_portal",
            target_type="user",
            target_id=user.id,
            actor_user_id=user.id,
            outcome="denied",
            ip_address=request.client.host if request.client else "",
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Wrong credentials.")

    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is deactivated.")
    if not user.is_verified:
        record_audit(
            db,
            action="login_denied_unverified_email",
            target_type="user",
            target_id=user.id,
            actor_user_id=user.id,
            outcome="denied",
            ip_address=request.client.host if request.client else "",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Email verification required. Please verify your email token before signing in or onboarding.",
        )

    login_lockout.record_success(lock_key)
    user.last_seen_at = datetime.now(timezone.utc)
    token = create_access_token(subject=user.id, token_version=user.token_version)
    record_audit(
        db,
        action="login_success",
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
        username=user.username,
        is_verified=user.is_verified,
        onboarding_completed=user.onboarding_completed,
    )


@router.post("/logout")
def logout(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    current_user.token_version += 1
    record_audit(db, action="logout", target_type="user", target_id=current_user.id, actor_user_id=current_user.id)
    db.commit()
    return {"message": "Logged out and active session tokens revoked."}


@router.post("/forgot-password")
def forgot_password(payload: ForgotPasswordRequest, request: Request, db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    check_password_rate_limit(request, email)
    current_settings = get_settings()
    user = db.query(User).filter(User.email == email, User.is_deleted.is_(False)).first()
    token_preview = None
    if user:
        raw_token = generate_secure_token()
        token_hash = hash_token(raw_token)
        db.add(
            AuthToken(
                user_id=user.id,
                token_type="password_reset",
                token_hash=token_hash,
                expires_at=datetime.now(timezone.utc) + timedelta(hours=2),
            )
        )
        record_audit(db, action="password_reset_requested", target_type="user", target_id=user.id, actor_user_id=user.id)
        db.commit()
        sent_email = False
        prof = db.query(Profile).filter(Profile.user_id == user.id).first()
        greet_name = (prof.display_name if prof and prof.display_name else user.email) if user.is_admin else user.username
        reset_path = "/admin" if user.is_admin else "/"
        reset_url = f"{current_settings.FRONTEND_URL.rstrip('/')}{reset_path}?reset={raw_token}"
        text_body = (
            f"Hi {greet_name},\n\n"
            f"We received a request to reset your Konect.US password. Open the link below to choose a new password:\n\n"
            f"{reset_url}\n\n"
            f"Or paste this reset code in the app:\n{raw_token}\n\n"
            f"This code expires in 2 hours. If you did not request a password reset, you can ignore this email."
        )
        html_body = render_transactional_html(
            greeting=f"Hi {greet_name},",
            intro="We received a request to reset your Konect.US password. Click below to choose a new password.",
            action_label="Reset Password",
            action_url=reset_url,
            code_label="Or copy and paste this reset code:",
            code_value=raw_token,
            footer_note="This code expires in 2 hours. If you did not request this, you can safely ignore this message.",
        )
        try:
            email_res = send_transactional_email_detailed(
                user.email,
                "Reset your Konect.US password",
                text_body,
                html_body=html_body,
                category="password_reset",
                idempotency_key=f"pwreset-{token_hash[:24]}",
            )
            sent_email = email_res.accepted
            record_email_audit(db, category="password_reset", result=email_res, actor_user_id=user.id)
            if not sent_email and email_res.status != "unconfigured":
                logger.error(
                    "Password reset email failed for user_id=%s provider=%s status=%s",
                    user.id,
                    email_res.provider,
                    email_res.status,
                )
        except Exception as exc:
            logger.error("Unexpected error sending password reset email for user_id=%s: %s", user.id, type(exc).__name__)
            sent_email = False
        if not sent_email and not current_settings.is_production and current_settings.APP_ENV == "development":
            token_preview = raw_token
    return {
        "message": "If an account exists for that email, password reset instructions have been issued.",
        "reset_token_preview": token_preview,
    }


@router.post("/reset-password")
def reset_password(payload: ResetPasswordRequest, request: Request, db: Session = Depends(get_db)):
    check_verify_rate_limit(request)
    thash = hash_token(payload.token.strip())
    now = datetime.now(timezone.utc)
    rec = (
        db.query(AuthToken)
        .filter(
            AuthToken.token_type == "password_reset",
            AuthToken.token_hash == thash,
            AuthToken.used_at.is_(None),
        )
        .first()
    )
    if not rec:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid reset token.")
    if _as_utc(rec.expires_at) < now:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Reset token has expired.")

    user = db.query(User).filter(User.id == rec.user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    user.password_hash = hash_password(payload.new_password)
    user.token_version += 1
    # Invalidate all unused password reset tokens for this user once password changes
    (
        db.query(AuthToken)
        .filter(
            AuthToken.user_id == user.id,
            AuthToken.token_type == "password_reset",
            AuthToken.used_at.is_(None),
        )
        .update({"used_at": now}, synchronize_session=False)
    )
    record_audit(db, action="password_reset_completed", target_type="user", target_id=user.id, actor_user_id=user.id)
    db.commit()
    return {"message": "Password reset successfully. Please log in with your new password."}


@router.post("/delete-account")
def delete_account(
    payload: DeleteAccountRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.is_root_admin or current_user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin accounts cannot be deleted.",
        )
    if not verify_password(payload.password, current_user.password_hash):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Incorrect password.")

    uid = current_user.id
    record_audit(db, action="account_deleted", target_type="user", target_id=uid, actor_user_id=uid)
    db.delete(current_user)
    db.commit()
    return {"deleted": True, "message": "Your account and associated private data have been permanently deleted."}
