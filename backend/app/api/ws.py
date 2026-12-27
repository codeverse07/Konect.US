import asyncio
from datetime import datetime, timezone
from typing import List, Optional, Tuple
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.security import decode_token
from app.core.websocket import ws_manager
from app.models.messaging import RoomParticipant
from app.models.user import User, UserPreference

router = APIRouter()


def _load_ws_context(user_id: Optional[str], ver) -> Optional[Tuple[List[str], bool]]:
    if not user_id:
        return None
    db: Session = SessionLocal()
    try:
        user = (
            db.query(User)
            .filter(
                User.id == user_id,
                User.is_deleted.is_(False),
                User.is_active.is_(True),
                User.is_verified.is_(True),
            )
            .first()
        )
        if not user or user.token_version != ver:
            return None
        my_rooms = [
            rp.room_id
            for rp in db.query(RoomParticipant)
            .filter(RoomParticipant.user_id == user.id, RoomParticipant.left_at.is_(None))
            .all()
        ]
        pref = db.query(UserPreference).filter(UserPreference.user_id == user.id).first()
        allow_typing = True if not pref else bool(pref.allow_typing_indicators)
        return my_rooms, allow_typing
    finally:
        db.close()


def _is_room_participant(room_id: str, user_id: str) -> bool:
    db_chk: Session = SessionLocal()
    try:
        ok = (
            db_chk.query(RoomParticipant)
            .filter(
                RoomParticipant.room_id == room_id,
                RoomParticipant.user_id == user_id,
                RoomParticipant.left_at.is_(None),
            )
            .first()
        )
        return ok is not None
    finally:
        db_chk.close()


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, token: str = ""):
    payload = decode_token(token)
    if not payload or payload.get("type") != "access":
        await websocket.close(code=4001)
        return

    user_id = payload.get("sub")
    ver = payload.get("ver")
    ws_ctx = await asyncio.to_thread(_load_ws_context, user_id, ver)
    if ws_ctx is None:
        await websocket.close(code=4001)
        return
    my_rooms, allow_typing = ws_ctx

    await ws_manager.connect(websocket, user_id)
    for rid in my_rooms:
        ws_manager.join_room(websocket, rid)

    try:
        while True:
            data = await websocket.receive_json()
            ev_type = data.get("type")
            if ev_type == "join_room":
                rid = data.get("room_id")
                if rid and await asyncio.to_thread(_is_room_participant, rid, user_id):
                    ws_manager.join_room(websocket, rid)
            elif ev_type == "leave_room":
                rid = data.get("room_id")
                if rid:
                    ws_manager.leave_room(websocket, rid)
            elif ev_type == "typing" and allow_typing:
                rid = data.get("room_id")
                is_typing = bool(data.get("is_typing", False))
                if rid:
                    await ws_manager.broadcast_to_room(
                        rid,
                        {
                            "type": "typing",
                            "room_id": rid,
                            "user_id": user_id,
                            "is_typing": is_typing,
                            "timestamp": datetime.now(timezone.utc).isoformat(),
                        },
                        exclude_user_id=user_id,
                    )
            elif ev_type == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        uid = ws_manager.disconnect(websocket)
        if uid and not ws_manager.is_user_online(uid):
            await ws_manager.broadcast_presence(uid, online=False)
    except Exception:
        ws_manager.disconnect(websocket)
