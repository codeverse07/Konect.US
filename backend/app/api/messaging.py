import asyncio
from datetime import datetime, timezone
import logging
from typing import Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.ai_harmony.graph import execute_harmony_pipeline
from app.ai_harmony.personality.engine import run_stage1b_background_learning

logger = logging.getLogger("konect.messaging")
from app.api.deps import get_current_user, require_non_admin_user, require_room_access
from app.core.audit import record_audit
from app.core.database import SessionLocal, get_db
from app.core.websocket import ws_manager
from app.models.harmony import Notification, SafetyReport
from app.models.messaging import Conversation, Message, MessageReaction, Room, RoomParticipant
from app.models.user import Profile, User, UserPreference
from app.schemas.messaging import (
    DirectRoomCreate,
    MessageCreate,
    MessageEdit,
    MessageOut,
    ReactionOut,
    ReactionToggle,
    RoomAISettingUpdate,
    RoomSummaryOut,
    RoomTitleUpdate,
)

router = APIRouter(
    prefix="/api/messaging",
    tags=["Real-Time Messaging"],
    dependencies=[Depends(require_non_admin_user)],
)


def generate_temp_room_title(
    db: Session,
    *,
    owner_user_id: str,
    room_type: str,
    base_title: str = "New Reflection",
) -> str:
    """Assign a readable temporary title without colliding with active rooms of the same type."""
    existing_titles = {
        row[0].strip()
        for row in db.query(Room.title)
        .filter(
            Room.owner_user_id == owner_user_id,
            Room.room_type == room_type,
            Room.is_active.is_(True),
        )
        .all()
        if row[0]
    }
    if base_title not in existing_titles:
        return base_title
    idx = 2
    while f"{base_title} {idx}" in existing_titles:
        idx += 1
    return f"{base_title} {idx}"


def serialize_message(db: Session, msg: Message) -> MessageOut:
    sender_name = "NIA" if msg.sender_type == "ai" else ("System" if msg.sender_type == "system" else "Participant")
    avatar_color = "#14b8a6" if msg.sender_type == "ai" else "#64748b"
    if msg.sender_user_id:
        prof = db.query(Profile).filter(Profile.user_id == msg.sender_user_id).first()
        if prof:
            sender_name = prof.display_name
            avatar_color = prof.avatar_color
    reactions = db.query(MessageReaction).filter(MessageReaction.message_id == msg.id).all()
    return MessageOut(
        id=msg.id,
        conversation_id=msg.conversation_id,
        room_id=msg.room_id,
        sender_user_id=msg.sender_user_id,
        sender_name=sender_name,
        sender_avatar_color=avatar_color,
        sender_type=msg.sender_type,
        content="[Message removed]" if msg.is_deleted else msg.content,
        reply_to_id=msg.reply_to_id,
        delivery_status=msg.delivery_status,
        metadata_json=msg.metadata_json or {},
        is_edited=msg.is_edited,
        is_deleted=msg.is_deleted,
        reactions=[ReactionOut(id=r.id, user_id=r.user_id, emoji=r.emoji) for r in reactions],
        created_at=msg.created_at,
        updated_at=msg.updated_at,
    )


@router.get("/rooms", response_model=List[RoomSummaryOut])
def list_my_rooms(
    room_type: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    parts = (
        db.query(RoomParticipant)
        .filter(RoomParticipant.user_id == current_user.id, RoomParticipant.left_at.is_(None))
        .all()
    )
    results: List[RoomSummaryOut] = []
    for part in parts:
        room = db.query(Room).filter(Room.id == part.room_id, Room.is_active.is_(True)).first()
        if not room:
            continue
        if room_type and room.room_type != room_type:
            continue
        conv = db.query(Conversation).filter(Conversation.room_id == room.id).first()
        if not conv:
            continue
        last_msg = (
            db.query(Message)
            .filter(Message.conversation_id == conv.id, Message.is_deleted.is_(False))
            .order_by(Message.created_at.desc())
            .first()
        )
        unread_q = db.query(Message).filter(
            Message.conversation_id == conv.id,
            Message.sender_user_id != current_user.id,
            Message.is_deleted.is_(False),
        )
        if part.last_read_at:
            unread_q = unread_q.filter(Message.created_at > part.last_read_at)
        unread_count = unread_q.count()

        peer_parts = db.query(RoomParticipant).filter(RoomParticipant.room_id == room.id, RoomParticipant.left_at.is_(None)).all()
        p_info = []
        for pp in peer_parts:
            prof = db.query(Profile).filter(Profile.user_id == pp.user_id).first()
            pref = db.query(UserPreference).filter(UserPreference.user_id == pp.user_id).first()
            p_info.append({
                "user_id": pp.user_id,
                "display_name": prof.display_name if prof else "User",
                "avatar_color": prof.avatar_color if prof else "#6366f1",
                "online": bool((not pref or pref.show_online_status) and ws_manager.is_user_online(pp.user_id)),
            })

        results.append(
            RoomSummaryOut(
                id=room.id,
                room_type=room.room_type,
                title=room.title,
                conversation_id=conv.id,
                mode=conv.mode,
                is_frozen_for_safety=room.is_frozen_for_safety,
                is_terminated=bool((room.metadata_json or {}).get("terminated", False)),
                ai_enabled=room.ai_enabled,
                unread_count=unread_count,
                last_message_preview=(last_msg.content[:90] if last_msg else ""),
                last_message_at=(last_msg.created_at if last_msg else room.updated_at),
                participants=p_info,
            )
        )
    results.sort(key=lambda r: r.last_message_at or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    return results


@router.post("/direct", response_model=RoomSummaryOut, status_code=status.HTTP_201_CREATED)
async def create_or_get_direct_room(
    payload: DirectRoomCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    def _get_or_create_direct():
        if payload.peer_user_id == current_user.id:
            raise HTTPException(status_code=400, detail="Cannot start a direct conversation with yourself; use Inner Sanctuary.")
        peer = db.query(User).filter(User.id == payload.peer_user_id, User.is_deleted.is_(False)).first()
        if not peer:
            raise HTTPException(status_code=404, detail="Recipient user not found.")

        # Reuse existing direct room between these two users if present
        my_directs = (
            db.query(Room)
            .join(RoomParticipant, RoomParticipant.room_id == Room.id)
            .filter(Room.room_type == "direct", RoomParticipant.user_id == current_user.id, RoomParticipant.left_at.is_(None))
            .all()
        )
        for r in my_directs:
            pids = {
                p.user_id
                for p in db.query(RoomParticipant).filter(RoomParticipant.room_id == r.id, RoomParticipant.left_at.is_(None)).all()
            }
            if pids == {current_user.id, peer.id}:
                conv = db.query(Conversation).filter(Conversation.room_id == r.id).first()
                return (
                    RoomSummaryOut(
                        id=r.id,
                        room_type=r.room_type,
                        title=r.title,
                        conversation_id=conv.id,
                        mode=conv.mode,
                        is_frozen_for_safety=r.is_frozen_for_safety,
                        ai_enabled=r.ai_enabled,
                        unread_count=0,
                        participants=[],
                    ),
                    peer.id,
                    False,
                )

        peer_prof = db.query(Profile).filter(Profile.user_id == peer.id).first()
        my_prof = db.query(Profile).filter(Profile.user_id == current_user.id).first()
        title = payload.title or f"{my_prof.display_name if my_prof else current_user.username} & {peer_prof.display_name if peer_prof else peer.username}"

        room = Room(room_type="direct", title=title, owner_user_id=current_user.id, ai_enabled=True)
        db.add(room)
        db.flush()
        db.add(RoomParticipant(room_id=room.id, user_id=current_user.id, role="owner"))
        db.add(RoomParticipant(room_id=room.id, user_id=peer.id, role="participant"))
        conv = Conversation(room_id=room.id, kind="direct", title=title, mode="connect")
        db.add(conv)
        db.commit()
        db.refresh(room)
        return (
            RoomSummaryOut(
                id=room.id,
                room_type=room.room_type,
                title=room.title,
                conversation_id=conv.id,
                mode=conv.mode,
                is_frozen_for_safety=False,
                is_terminated=False,
                ai_enabled=True,
                unread_count=0,
                participants=[],
            ),
            peer.id,
            True,
        )

    out, peer_id, created = await run_in_threadpool(_get_or_create_direct)
    if created:
        ws_manager.ensure_user_joined_room(current_user.id, out.id)
        ws_manager.ensure_user_joined_room(peer_id, out.id)
        await ws_manager.send_to_user(
            peer_id,
            {
                "type": "room_created",
                "room_id": out.id,
                "room_type": "direct",
                "title": out.title,
                "actor_user_id": current_user.id,
            },
        )
    return out


@router.get("/rooms/{room_id}/messages", response_model=List[MessageOut])
def get_room_messages(
    room_id: str,
    limit: int = 80,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    room = require_room_access(db, room_id, current_user)
    conv = db.query(Conversation).filter(Conversation.room_id == room.id).first()
    if not conv:
        return []
    msgs = (
        db.query(Message)
        .filter(Message.conversation_id == conv.id)
        .order_by(Message.created_at.asc())
        .limit(min(200, max(1, limit)))
        .all()
    )
    return [serialize_message(db, m) for m in msgs]


async def _process_harmony_for_message(
    db: Session,
    *,
    room: Room,
    conv: Conversation,
    user_msg: Message,
    acting_user_id: str,
):
    open_safety_flags = await run_in_threadpool(
        lambda: db.query(SafetyReport)
        .filter(SafetyReport.room_id == room.id, SafetyReport.status.in_(["open", "escalated"]))
        .count()
    )
    decision, intervention = await execute_harmony_pipeline(
        db,
        room=room,
        conversation=conv,
        trigger_message=user_msg,
        acting_user_id=acting_user_id,
        existing_safety_flags=open_safety_flags,
    )

    def _finalize_harmony_sync():
        ai_out_local: Optional[MessageOut] = None
        if decision.decision_type == "ESCALATE":
            room.is_frozen_for_safety = True
            db.add(
                SafetyReport(
                    reporter_user_id=acting_user_id,
                    room_id=room.id,
                    category="human_escalation",
                    severity="high",
                    description=f"Automated safety escalation triggered: {decision.reason}",
                    status="escalated",
                )
            )
            record_audit(
                db,
                action="harmony_safety_escalation",
                target_type="room",
                target_id=room.id,
                actor_user_id=acting_user_id,
                outcome="escalated",
                details={"reason": decision.reason},
            )

        if decision.decision_type in ("RESPOND", "SUGGEST", "ESCALATE") and decision.message_text:
            ai_msg = Message(
                conversation_id=conv.id,
                room_id=room.id,
                sender_user_id=None,
                sender_type="ai",
                content=decision.message_text,
                delivery_status="delivered",
                metadata_json={
                    "intervention_id": intervention.id,
                    "decision_type": decision.decision_type,
                    "possible_emotion": decision.possible_emotion,
                    "confidence": decision.confidence,
                    "evidence": decision.evidence,
                    "alternative_interpretation": decision.alternative_interpretation,
                    "common_ground_candidates": decision.common_ground_candidates,
                    "selected_agents": decision.selected_agents,
                    "provider_used": decision.provider_used,
                    "model_used": decision.model_used,
                    "personality_mode": decision.personality_mode,
                    "personality_note": decision.personality_note,
                },
            )
            db.add(ai_msg)
            db.flush()
            intervention.output_message_id = ai_msg.id
            ai_out_local = serialize_message(db, ai_msg)

        pids = [
            p.user_id
            for p in db.query(RoomParticipant)
            .filter(RoomParticipant.room_id == room.id, RoomParticipant.left_at.is_(None))
            .all()
        ]
        db.commit()
        p_trace = (intervention.trace_json or {}).get("personality") or {}
        llm_u_local = p_trace.get("llm_understanding_snapshot")
        return ai_out_local, pids, intervention.gate_route, intervention.id, room.id, room.room_type, conv.id, user_msg.id, user_msg.content, llm_u_local

    ai_out, participant_ids, gate_route, iv_id, r_id, r_type, c_id, msg_id, msg_content, llm_u = await run_in_threadpool(
        _finalize_harmony_sync
    )

    async def _emit_to_room_and_users(event: Dict) -> None:
        await ws_manager.broadcast_to_room(r_id, event)
        for uid in participant_ids:
            ws_manager.ensure_user_joined_room(uid, r_id)
            await ws_manager.send_to_user(uid, event)

    # Broadcast AFTER db.commit() so any client refetch sees committed rows;
    # send to both room sockets and user sockets to avoid join_room race conditions.
    if ai_out is not None:
        await _emit_to_room_and_users({"type": "message", "room_id": r_id, "message": ai_out.model_dump(mode="json")})
    else:
        await _emit_to_room_and_users(
            {
                "type": "harmony_decision",
                "room_id": r_id,
                "decision_type": decision.decision_type,
                "reason": decision.reason,
                "intervention_id": iv_id,
            }
        )
    if decision.decision_type == "ESCALATE":
        await _emit_to_room_and_users({"type": "safety_freeze", "room_id": r_id, "reason": decision.reason})

    # Stage 1B Background Learning Path (post-commit, post-broadcast, idempotent, offloaded from event loop!)
    # Skipped on REJECT or ESCALATE to never learn from unauthorized or crisis messages.
    def _run_learning_sync() -> Dict:
        if gate_route in ("REJECT", "ESCALATE"):
            return {"completed": False, "reason": f"skipped_gate_{gate_route.lower()}", "observations_added": 0}
        learn_db = SessionLocal()
        try:
            return run_stage1b_background_learning(
                learn_db,
                room_id=r_id,
                room_type=r_type,
                conversation_id=c_id,
                user_id=acting_user_id,
                source_message_id=msg_id,
                latest_message=msg_content,
                llm_understanding=llm_u if isinstance(llm_u, dict) else None,
            )
        except Exception as exc:
            logger.warning("Post-response personality learning skipped (%s).", type(exc).__name__)
            return {"completed": False, "reason": f"error:{type(exc).__name__}", "observations_added": 0}
        finally:
            learn_db.close()

    bg_result = await asyncio.to_thread(_run_learning_sync)

    # Record honest background learning completion status inside AIIntervention.trace_json
    def _record_bg_result_sync() -> None:
        try:
            t_json = dict(intervention.trace_json or {})
            p_json = dict(t_json.get("personality") or {})
            p_json["background_learning"] = {
                "completed": bool(bg_result.get("completed", False)),
                "reason": str(bg_result.get("reason", "")),
                "observations_added": int(bg_result.get("observations_added", 0)),
            }
            t_json["personality"] = p_json
            intervention.trace_json = t_json
            db.commit()
        except Exception:
            db.rollback()

    await run_in_threadpool(_record_bg_result_sync)

    return decision, intervention, ai_out


_bg_harmony_tasks: set[asyncio.Task] = set()


def spawn_harmony_background(room_id: str, conv_id: str, msg_id: str, acting_user_id: str) -> asyncio.Task:
    task = asyncio.create_task(_run_harmony_background(room_id, conv_id, msg_id, acting_user_id))
    _bg_harmony_tasks.add(task)
    task.add_done_callback(_bg_harmony_tasks.discard)
    return task


async def _run_harmony_background(room_id: str, conv_id: str, msg_id: str, acting_user_id: str) -> None:
    db = SessionLocal()
    participant_ids = [acting_user_id]
    try:
        def _load_bg_ctx():
            r = db.query(Room).filter(Room.id == room_id).first()
            c = db.query(Conversation).filter(Conversation.id == conv_id).first()
            m = db.query(Message).filter(Message.id == msg_id).first()
            pids = [
                p.user_id
                for p in db.query(RoomParticipant)
                .filter(RoomParticipant.room_id == room_id, RoomParticipant.left_at.is_(None))
                .all()
            ] or [acting_user_id]
            return r, c, m, pids

        room, conv, user_msg, participant_ids = await run_in_threadpool(_load_bg_ctx)
        if room and conv and user_msg:
            await _process_harmony_for_message(
                db,
                room=room,
                conv=conv,
                user_msg=user_msg,
                acting_user_id=acting_user_id,
            )
    except Exception as exc:
        logger.exception("AI Harmony background processing failed for room=%s: %s", room_id, type(exc).__name__)
        try:
            await run_in_threadpool(db.rollback)
        except Exception:
            pass
        err_ev = {"type": "ai_error", "room_id": room_id, "detail": "NIA could not respond right now. Please try again."}
        await ws_manager.broadcast_to_room(room_id, err_ev)
        for uid in participant_ids:
            await ws_manager.send_to_user(uid, err_ev)
    finally:
        await run_in_threadpool(db.close)
        done_ev = {"type": "ai_thinking", "room_id": room_id, "thinking": False}
        await ws_manager.broadcast_to_room(room_id, done_ev)
        for uid in participant_ids:
            await ws_manager.send_to_user(uid, done_ev)


@router.post("/rooms/{room_id}/messages", response_model=Dict)
async def send_room_message(
    room_id: str,
    payload: MessageCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    def _save_user_message():
        room = require_room_access(db, room_id, current_user)
        if room.is_frozen_for_safety:
            raise HTTPException(
                status_code=423,
                detail="This conversation is paused for safety review. Please use the Safety & Support panel.",
            )
        if (room.metadata_json or {}).get("terminated"):
            raise HTTPException(
                status_code=409,
                detail="This conversation has been terminated and is now read-only.",
            )

        conv = db.query(Conversation).filter(Conversation.room_id == room.id).first()
        if not conv:
            raise HTTPException(status_code=404, detail="Conversation not found.")

        user_msg = Message(
            conversation_id=conv.id,
            room_id=room.id,
            sender_user_id=current_user.id,
            sender_type="user",
            content=payload.content.strip(),
            reply_to_id=payload.reply_to_id,
            delivery_status="delivered",
        )
        db.add(user_msg)
        db.flush()

        peers = (
            db.query(RoomParticipant)
            .filter(RoomParticipant.room_id == room.id, RoomParticipant.user_id != current_user.id, RoomParticipant.left_at.is_(None))
            .all()
        )
        notif_payloads = []
        peer_ids = []
        for p in peers:
            peer_ids.append(p.user_id)
            notif = Notification(
                user_id=p.user_id,
                kind="message",
                title=f"New message in {room.title}",
                body=user_msg.content[:140],
                link_url=f"/{'bridge' if room.room_type == 'bridge' else 'messages'}?room={room.id}",
            )
            db.add(notif)
            notif_payloads.append((p.user_id, notif.title, notif.body))

        # Commit human message & notifications FIRST so peers and REST calls have zero lag
        room.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(user_msg)
        user_out = serialize_message(db, user_msg)
        return room, conv, user_msg, user_out, peer_ids, notif_payloads, room.id, conv.id, user_msg.id, bool(room.ai_enabled)

    room, conv, user_msg, user_out, peer_ids, notif_payloads, r_id, c_id, msg_id, ai_enabled = await run_in_threadpool(
        _save_user_message
    )

    ws_manager.ensure_user_joined_room(current_user.id, r_id)
    for pid in peer_ids:
        ws_manager.ensure_user_joined_room(pid, r_id)

    await ws_manager.broadcast_to_room(
        r_id,
        {"type": "message", "room_id": r_id, "message": user_out.model_dump(mode="json")},
    )
    for uid, n_title, n_body in notif_payloads:
        await ws_manager.send_to_user(
            uid,
            {"type": "notification", "kind": "message", "room_id": r_id, "title": n_title, "body": n_body},
        )

    if payload.async_ai:
        if ai_enabled:
            thinking_ev = {"type": "ai_thinking", "room_id": r_id, "thinking": True}
            await ws_manager.broadcast_to_room(r_id, thinking_ev)
            await ws_manager.send_to_user(current_user.id, thinking_ev)
            for pid in peer_ids:
                await ws_manager.send_to_user(pid, thinking_ev)
            spawn_harmony_background(r_id, c_id, msg_id, current_user.id)
        return {
            "user_message": user_out.model_dump(mode="json"),
            "ai_message": None,
            "harmony_decision": None,
            "intervention_id": None,
            "ai_pending": ai_enabled,
        }

    decision, intervention, ai_out = await _process_harmony_for_message(
        db,
        room=room,
        conv=conv,
        user_msg=user_msg,
        acting_user_id=current_user.id,
    )
    return {
        "user_message": user_out.model_dump(mode="json"),
        "ai_message": ai_out.model_dump(mode="json") if ai_out else None,
        "harmony_decision": decision.model_dump(mode="json"),
        "intervention_id": intervention.id,
    }


@router.patch("/messages/{message_id}", response_model=MessageOut)
async def edit_message(
    message_id: str,
    payload: MessageEdit,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    def _edit_sync():
        msg = db.query(Message).filter(Message.id == message_id).first()
        if not msg:
            raise HTTPException(status_code=404, detail="Message not found.")
        require_room_access(db, msg.room_id, current_user)
        if msg.sender_user_id != current_user.id:
            raise HTTPException(status_code=403, detail="You can only edit your own messages.")
        if msg.is_deleted:
            raise HTTPException(status_code=400, detail="Cannot edit a deleted message.")
        msg.content = payload.content.strip()
        msg.is_edited = True
        db.commit()
        db.refresh(msg)
        return msg.room_id, serialize_message(db, msg)

    room_id, out = await run_in_threadpool(_edit_sync)
    await ws_manager.broadcast_to_room(
        room_id,
        {
            "type": "message_updated",
            "room_id": room_id,
            "change_kind": "edit",
            "actor_user_id": current_user.id,
            "message": out.model_dump(mode="json"),
        },
    )
    return out


@router.delete("/messages/{message_id}", response_model=MessageOut)
async def delete_message(
    message_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    def _delete_sync():
        msg = db.query(Message).filter(Message.id == message_id).first()
        if not msg:
            raise HTTPException(status_code=404, detail="Message not found.")
        require_room_access(db, msg.room_id, current_user)
        if msg.sender_user_id != current_user.id:
            raise HTTPException(status_code=403, detail="You can only delete your own messages.")
        msg.is_deleted = True
        msg.content = "[Message removed]"
        db.commit()
        db.refresh(msg)
        return msg.room_id, serialize_message(db, msg)

    room_id, out = await run_in_threadpool(_delete_sync)
    await ws_manager.broadcast_to_room(
        room_id,
        {
            "type": "message_updated",
            "room_id": room_id,
            "change_kind": "delete",
            "actor_user_id": current_user.id,
            "message": out.model_dump(mode="json"),
        },
    )
    return out


@router.post("/messages/{message_id}/reactions", response_model=MessageOut)
async def toggle_reaction(
    message_id: str,
    payload: ReactionToggle,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    def _toggle_sync():
        msg = db.query(Message).filter(Message.id == message_id).first()
        if not msg:
            raise HTTPException(status_code=404, detail="Message not found.")
        require_room_access(db, msg.room_id, current_user)
        existing = (
            db.query(MessageReaction)
            .filter(
                MessageReaction.message_id == message_id,
                MessageReaction.user_id == current_user.id,
                MessageReaction.emoji == payload.emoji,
            )
            .first()
        )
        if existing:
            db.delete(existing)
        else:
            db.add(MessageReaction(message_id=message_id, user_id=current_user.id, emoji=payload.emoji))
        db.commit()
        db.refresh(msg)
        return msg.room_id, serialize_message(db, msg)

    room_id, out = await run_in_threadpool(_toggle_sync)
    await ws_manager.broadcast_to_room(
        room_id,
        {
            "type": "message_updated",
            "room_id": room_id,
            "change_kind": "reaction",
            "emoji": payload.emoji,
            "actor_user_id": current_user.id,
            "message": out.model_dump(mode="json"),
        },
    )
    return out


@router.post("/rooms/{room_id}/read")
async def mark_room_read(
    room_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    def _mark_read_sync():
        require_room_access(db, room_id, current_user)
        part = (
            db.query(RoomParticipant)
            .filter(RoomParticipant.room_id == room_id, RoomParticipant.user_id == current_user.id)
            .first()
        )
        now = datetime.now(timezone.utc)
        if part:
            part.last_read_at = now
        # Mark peer messages delivered->read if user permits read receipts
        pref = db.query(UserPreference).filter(UserPreference.user_id == current_user.id).first()
        emit_receipt = not pref or pref.allow_read_receipts
        if emit_receipt:
            (
                db.query(Message)
                .filter(Message.room_id == room_id, Message.sender_user_id != current_user.id, Message.delivery_status != "read")
                .update({"delivery_status": "read"}, synchronize_session=False)
            )
        db.commit()
        return emit_receipt, now

    emit_receipt, now = await run_in_threadpool(_mark_read_sync)
    if emit_receipt:
        await ws_manager.broadcast_to_room(
            room_id,
            {"type": "read_receipt", "room_id": room_id, "user_id": current_user.id, "read_at": now.isoformat()},
            exclude_user_id=current_user.id,
        )
    return {"ok": True}


@router.patch("/rooms/{room_id}/ai")
async def update_room_ai_setting(
    room_id: str,
    payload: RoomAISettingUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    def _update_ai_sync():
        room = require_room_access(db, room_id, current_user)
        room.ai_enabled = payload.ai_enabled
        db.commit()
        return room.id, room.ai_enabled

    r_id, ai_enabled = await run_in_threadpool(_update_ai_sync)
    await ws_manager.broadcast_to_room(
        r_id,
        {"type": "room_ai_updated", "room_id": r_id, "ai_enabled": ai_enabled, "actor_user_id": current_user.id},
    )
    return {"room_id": r_id, "ai_enabled": ai_enabled}


@router.patch("/rooms/{room_id}/title")
async def update_room_title(
    room_id: str,
    payload: RoomTitleUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    def _update_title_sync():
        room = require_room_access(db, room_id, current_user)
        if room.room_type == "bridge":
            raise HTTPException(
                status_code=400,
                detail="Shared conversation titles are managed inside Shared Conversations.",
            )
        if room.room_type == "sanctuary" and room.owner_user_id != current_user.id:
            record_audit(
                db,
                action="unauthorized_room_rename",
                target_type="room",
                target_id=room_id,
                actor_user_id=current_user.id,
                outcome="denied",
            )
            db.commit()
            raise HTTPException(status_code=403, detail="You do not have access to this room.")

        clean_title = payload.title.strip()
        room.title = clean_title
        db.query(Conversation).filter(Conversation.room_id == room.id).update(
            {"title": clean_title}, synchronize_session=False
        )

        participant_ids = [
            p.user_id
            for p in db.query(RoomParticipant)
            .filter(RoomParticipant.room_id == room.id, RoomParticipant.left_at.is_(None))
            .all()
        ]
        record_audit(
            db,
            action="room_renamed",
            target_type="room",
            target_id=room.id,
            actor_user_id=current_user.id,
        )
        db.commit()
        return room.id, clean_title, participant_ids

    r_id, new_title, participant_ids = await run_in_threadpool(_update_title_sync)
    ev: Dict = {
        "type": "room_title_updated",
        "room_id": r_id,
        "title": new_title,
        "actor_user_id": current_user.id,
    }
    await ws_manager.broadcast_to_room(r_id, ev)
    for uid in participant_ids:
        await ws_manager.send_to_user(uid, ev)
    return {"room_id": r_id, "title": new_title}


@router.post("/rooms/{room_id}/terminate")
async def terminate_room(
    room_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from app.models.bridge import BridgeSession

    def _terminate_sync():
        room = require_room_access(db, room_id, current_user)
        meta = dict(room.metadata_json or {})
        meta["terminated"] = True
        meta["terminated_at"] = datetime.now(timezone.utc).isoformat()
        meta["terminated_by"] = current_user.id
        room.metadata_json = meta

        bridge = db.query(BridgeSession).filter(BridgeSession.room_id == room.id).first()
        if bridge:
            bridge.status = "terminated"
            bridge.concluded_at = datetime.now(timezone.utc)

        prof = db.query(Profile).filter(Profile.user_id == current_user.id).first()
        actor_name = prof.display_name if prof else current_user.username
        conv = db.query(Conversation).filter(Conversation.room_id == room.id).first()
        sys_out = None
        if conv:
            sys_msg = Message(
                conversation_id=conv.id,
                room_id=room.id,
                sender_type="system",
                content=f"Conversation ended by {actor_name}. This session is now closed and read-only.",
                delivery_status="delivered",
            )
            db.add(sys_msg)
            db.flush()
            sys_out = serialize_message(db, sys_msg)

        record_audit(db, action="room_terminated", target_type="room", target_id=room.id, actor_user_id=current_user.id)
        db.commit()
        return room.id, sys_out

    r_id, sys_out = await run_in_threadpool(_terminate_sync)
    if sys_out:
        await ws_manager.broadcast_to_room(
            r_id,
            {"type": "message", "room_id": r_id, "message": sys_out.model_dump(mode="json")},
        )
    await ws_manager.broadcast_to_room(
        r_id,
        {"type": "session_terminated", "room_id": r_id, "terminated_by": current_user.id, "actor_user_id": current_user.id},
    )
    return {"room_id": r_id, "is_terminated": True}
