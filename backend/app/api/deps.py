from typing import Optional
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.database import get_db
from app.core.security import decode_token, rate_limiter
from app.models.messaging import Room, RoomParticipant
from app.models.user import User

bearer_scheme = HTTPBearer(auto_error=False)


def check_rate_limit(request: Request) -> None:
    client_ip = request.client.host if request.client else "unknown"
    if not rate_limiter.check(client_ip):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Please pause briefly and try again.",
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
