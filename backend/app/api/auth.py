from datetime import datetime, timedelta, timezone
import logging
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import check_rate_limit, get_current_user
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
    generate_secure_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models.user import AdminInvite, AuthToken, ConsentRecord, Profile, User, UserPreference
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


def _issue_and_send_verification(db: Session, *, user: User, display_name: str) -> tuple[bool, str]:
    current_settings = get_settings()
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
            expires_at=now + timedelta(hours=24),
        )
    )
    db.commit()

    verify_url = f"{current_settings.FRONTEND_URL.rstrip('/')}/?verify={raw_token}"
    text_body = (
        f"Hi {display_name},\n\n"
        f"Thank you for creating your Konect.US account. Please confirm your email address using the link below:\n\n"
        f"{verify_url}\n\n"
        f"Or enter this verification code in the app:\n{raw_token}\n\n"
        f"This confirmation expires in 24 hours. If you did not sign up for Konect.US, you can ignore this message."
    )
    html_body = render_transactional_html(
        greeting=f"Hi {display_name},",
        intro="Thank you for creating your Konect.US account. Please confirm your email address to activate your space.",
        action_label="Confirm Email Address",
        action_url=verify_url,
        code_label="Or copy and paste this verification code:",
        code_value=raw_token,
        footer_note="This confirmation expires in 24 hours. If you did not sign up for Konect.US, you can safely ignore this email.",
    )
    sent_email = False
    try:
        email_res = send_transactional_email_detailed(
            user.email,
            "Confirm your email for Konect.US",
            text_body,
            html_body=html_body,
            category="email_verification",
            idempotency_key=f"verify-{token_hash[:24]}",
        )
        sent_email = email_res.accepted
        record_email_audit(db, category="email_verification", result=email_res, actor_user_id=user.id)
    except Exception as exc:
        logger.error("Unexpected error dispatching verification email: %s", type(exc).__name__)
        sent_email = False
    return sent_email, raw_token


@router.post("/register", response_model=RegisterResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    check_rate_limit(request)
    email = payload.email.lower().strip()
    username = payload.username.lower().strip()

    # Block ANY admin email (root admin, existing admins, or admin onboarding/invite emails) from normal user registration
    is_admin_email = (
        email == settings.ROOT_ADMIN_EMAIL.lower().strip()
        or db.query(User).filter(User.email == email, User.is_admin.is_(True), User.is_deleted.is_(False)).first() is not None
        or db.query(AdminInvite).filter(AdminInvite.email == email).first() is not None
    )
    if is_admin_email:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Please use another email. This email is not permitted for user registration.",
        )

    if db.query(User).filter((User.email == email) | (User.username == username)).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email or username is already registered.")

    # Registration NEVER creates an admin account
    user = User(
        email=email,
        username=username,
        password_hash=hash_password(payload.password),
        is_active=True,
        is_verified=False,
        is_admin=False,
        is_root_admin=False,
        onboarding_completed=False,
    )
    db.add(user)
    db.flush()

    # Link any pending AdminInvite for this email (remains non-admin until verified + admin-approved)
    pending_inv = (
        db.query(AdminInvite)
        .filter(AdminInvite.email == email, AdminInvite.status == "pending_registration")
        .first()
    )
    if pending_inv:
        pending_inv.candidate_user_id = user.id

    display_name = payload.display_name.strip()
    db.add(Profile(user_id=user.id, display_name=display_name))
    db.add(UserPreference(user_id=user.id))
    for scope in ("sanctuary_memory", "bridge_ai", "shared_insights"):
        db.add(ConsentRecord(user_id=user.id, scope=scope, granted=True))

    record_audit(
        db,
        action="user_registered",
        target_type="user",
        target_id=user.id,
        actor_user_id=user.id,
        ip_address=request.client.host if request.client else "",
    )
    current_settings = get_settings()
    sent_email, raw_token = _issue_and_send_verification(db, user=user, display_name=display_name)

    return RegisterResponse(
        user_id=user.id,
        email=user.email,
        username=user.username,
        is_verified=user.is_verified,
        verification_token_preview=raw_token if (not sent_email and not current_settings.is_production and current_settings.APP_ENV == "development") else None,
        message=(
            "Account created. Check your email and verify your token before signing in."
            if sent_email
            else "Account created. Verify your email token before signing in."
        ),
    )


@router.post("/resend-verification")
def resend_verification(payload: ResendVerificationRequest, request: Request, db: Session = Depends(get_db)):
    check_rate_limit(request)
    current_settings = get_settings()
    ident = payload.email_or_username.lower().strip()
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
    preview = None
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


@router.post("/verify-email")
async def verify_email(payload: VerifyEmailRequest, db: Session = Depends(get_db)):
    thash = hash_token(payload.token.strip())
    now = datetime.now(timezone.utc)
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
    exp = rec.expires_at.replace(tzinfo=timezone.utc) if rec.expires_at.tzinfo is None else rec.expires_at
    if exp < now:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Verification token has expired.")

    user = db.query(User).filter(User.id == rec.user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    user.is_verified = True
    rec.used_at = now

    # Move matching AdminInvite to pending_approval once email token is verified & notify existing admins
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
    if pending_inv:
        is_admin_candidate = True
        pending_inv.candidate_user_id = user.id
        pending_inv.status = "pending_approval"
        cand_name = pending_inv.candidate_name or user.email

        current_settings = get_settings()
        admin_url = f"{current_settings.FRONTEND_URL.rstrip('/')}/admin"
        admins = db.query(User).filter(User.is_admin.is_(True), User.is_active.is_(True), User.is_deleted.is_(False)).all()
        for adm in admins:
            notif = Notification(
                user_id=adm.id,
                kind="invitation",
                title="Admin Onboarding Pending Approval",
                body=f"{cand_name} ({user.email}) verified their email and is awaiting admin approval.",
                link_url="/admin",
            )
            db.add(notif)
            await ws_manager.send_to_user(
                adm.id,
                {
                    "type": "notification",
                    "kind": "invitation",
                    "title": notif.title,
                    "body": notif.body,
                    "admin_invite_id": pending_inv.id,
                },
            )
            adm_prof = db.query(Profile).filter(Profile.user_id == adm.id).first()
            adm_greet = adm_prof.display_name if adm_prof and adm_prof.display_name else "Administrator"
            text_notice = (
                f"Hi {adm_greet},\n\n"
                f"{cand_name} ({user.email}) has verified their email address and is awaiting approval in the Konect.US Admin Console.\n\n"
                f"Review in Admin Console:\n{admin_url}\n"
            )
            html_notice = render_transactional_html(
                greeting=f"Hi {adm_greet},",
                intro=f"{cand_name} ({user.email}) has verified their email address and is ready in the Admin Console to be approved or cancelled.",
                action_label="Review in Admin Console",
                action_url=admin_url,
                footer_note="You are receiving this notice because you are an active Konect.US Administrator.",
            )
            try:
                email_res = send_transactional_email_detailed(
                    adm.email,
                    "Konect.US: Admin Onboarding Ready for Approval",
                    text_notice,
                    html_body=html_notice,
                    category="admin_pending_notify",
                    idempotency_key=f"adm-pending-{pending_inv.id}-{adm.id}",
                )
                record_email_audit(db, category="admin_pending_notify", result=email_res, actor_user_id=user.id)
            except Exception as exc:
                logger.error("Unexpected error sending admin onboarding alert: %s", type(exc).__name__)

    record_audit(db, action="email_verified", target_type="user", target_id=user.id, actor_user_id=user.id)
    db.commit()
    return {
        "verified": True,
        "admin_pending_approval": is_admin_candidate,
        "message": (
            "Email verified. Existing administrators have been notified to approve or cancel your onboarding."
            if is_admin_candidate
            else "Email verified successfully."
        ),
    }


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    check_rate_limit(request)
    ident = payload.email_or_username.lower().strip()
    user = (
        db.query(User)
        .filter(((User.email == ident) | (User.username == ident)), User.is_deleted.is_(False))
        .first()
    )
    if not user or not verify_password(payload.password, user.password_hash):
        record_audit(
            db,
            action="login_failed",
            target_type="user",
            target_id=ident,
            outcome="denied",
            ip_address=request.client.host if request.client else "",
        )
        db.commit()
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
    check_rate_limit(request)
    current_settings = get_settings()
    user = db.query(User).filter(User.email == payload.email.lower().strip(), User.is_deleted.is_(False)).first()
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
def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)):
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
    exp = rec.expires_at.replace(tzinfo=timezone.utc) if rec.expires_at.tzinfo is None else rec.expires_at
    if exp < now:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Reset token has expired.")

    user = db.query(User).filter(User.id == rec.user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    user.password_hash = hash_password(payload.new_password)
    user.token_version += 1
    rec.used_at = now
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
