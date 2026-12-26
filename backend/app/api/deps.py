import ipaddress
from typing import Optional
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import (
    SlidingWindowRateLimiter,
    decode_token,
    login_ip_limiter,
    login_lockout,
    password_id_limiter,
    password_ip_limiter,
    rate_limiter,
    register_id_limiter,
    register_ip_limiter,
    verify_ip_limiter,
)
from app.models.messaging import Room, RoomParticipant
from app.models.user import User

bearer_scheme = HTTPBearer(auto_error=False)


def get_client_ip(request: Request) -> str:
    """Returns client IP, honoring proxy headers only when TRUST_PROXY_HEADERS is explicitly enabled."""
    if get_settings().TRUST_PROXY_HEADERS:
        for header in ("cf-connecting-ip", "x-forwarded-for", "x-real-ip"):
            raw = request.headers.get(header, "")
            if raw:
                candidate = raw.split(",")[0].strip()
                try:
                    return str(ipaddress.ip_address(candidate))
                except ValueError:
                    continue
    return request.client.host if request.client else "unknown"


def _enforce_limiter(limiter: SlidingWindowRateLimiter, key: str, detail: str) -> None:
    allowed, retry_after = limiter.check_with_retry(key)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=detail,
            headers={"Retry-After": str(retry_after)},
        )


def check_rate_limit(request: Request) -> None:
    client_ip = get_client_ip(request)
    _enforce_limiter(rate_limiter, client_ip, "Rate limit exceeded. Please pause briefly and try again.")


def check_register_rate_limit(request: Request, email: str) -> None:
    client_ip = get_client_ip(request)
    _enforce_limiter(
        register_ip_limiter,
        f"reg_ip:{client_ip}",
        "Too many signup attempts from this device. Please wait before trying again.",
    )
    _enforce_limiter(
        register_id_limiter,
        f"reg_email:{email.lower().strip()}",
        "Too many signup attempts for this email. Please check your inbox or wait before trying again.",
    )


def check_login_rate_limit(request: Request) -> None:
    client_ip = get_client_ip(request)
    _enforce_limiter(
        login_ip_limiter,
        f"login_ip:{client_ip}",
        "Too many sign-in attempts. Please wait a few minutes and try again.",
    )


def check_login_lockout(portal: str, identifier: str) -> str:
    lock_key = f"{portal}:{identifier.lower().strip()}"
    locked, retry_after = login_lockout.is_locked(lock_key)
    if locked:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed sign-in attempts. Please wait a few minutes and try again.",
            headers={"Retry-After": str(retry_after)},
        )
    return lock_key


def check_password_rate_limit(request: Request, identifier: Optional[str] = None) -> None:
    client_ip = get_client_ip(request)
    _enforce_limiter(
        password_ip_limiter,
        f"pw_ip:{client_ip}",
        "Too many password or verification requests. Please wait a few minutes and try again.",
    )
    if identifier:
        _enforce_limiter(
            password_id_limiter,
            f"pw_id:{identifier.lower().strip()}",
            "Too many requests for this email. Please check your inbox or wait a few minutes.",
        )


def check_verify_rate_limit(request: Request) -> None:
    client_ip = get_client_ip(request)
    _enforce_limiter(
        verify_ip_limiter,
        f"verify_ip:{client_ip}",
        "Too many verification attempts. Please wait a few minutes and try again.",
    )


def get_current_user(
    request: Request,
    creds: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if not creds or not creds.credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")
    payload = decode_token(creds.credentials)
    if not payload or payload.get("type") != "access":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token.")
    user_id = payload.get("sub")
    ver = payload.get("ver")
    user = db.query(User).filter(User.id == user_id, User.is_deleted.is_(False), User.is_active.is_(True)).first()
    if not user or user.token_version != ver:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired or revoked.")
    if not user.is_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Email verification required before accessing Konect.US.",
        )
    return user


def require_non_admin_user(current_user: User = Depends(get_current_user)) -> User:
    if current_user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin accounts are isolated from user chat and social features.",
        )
    return current_user


def require_room_access(db: Session, room_id: str, user: User) -> Room:
    if user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin accounts are isolated from user rooms.",
        )
    room = db.query(Room).filter(Room.id == room_id).first()
    if not room:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Room not found.")
    part = (
        db.query(RoomParticipant)
        .filter(
            RoomParticipant.room_id == room_id,
            RoomParticipant.user_id == user.id,
            RoomParticipant.left_at.is_(None),
        )
        .first()
    )
    if not part:
        record_audit(
            db,
            action="unauthorized_room_access",
            target_type="room",
            target_id=room_id,
            actor_user_id=user.id,
            outcome="denied",
            details={"room_type": room.room_type},
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have access to this room.")
    return room
