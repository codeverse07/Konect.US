from typing import Dict, List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.ai_harmony.service import generate_sanctuary_insight, reflect_on_journal
from app.api.deps import get_current_user, require_non_admin_user
from app.api.messaging import (
    _process_harmony_for_message,
    generate_temp_room_title,
    spawn_harmony_background,
)
from app.core.audit import record_audit
from app.core.database import get_db
from app.core.websocket import ws_manager
from app.models.messaging import (
    Conversation,
    EmotionalCheckIn,
    JournalEntry,
    Message,
    PersonalInsight,
    Room,
    RoomParticipant,
)
from app.models.user import User
from app.schemas.messaging import (
    CheckInCreate,
    CheckInOut,
    JournalCreate,
    JournalOut,
    PersonalInsightOut,
    RoomSummaryOut,
    SanctuarySessionCreate,
)

router = APIRouter(
    prefix="/api/sanctuary",
    tags=["Inner Sanctuary"],
    dependencies=[Depends(require_non_admin_user)],
)

REFLECTION_PROMPTS = [
    "What emotion has been asking for my attention today, and what might it be trying to protect?",
    "If a trusted friend felt what I am feeling right now, what gentle words would I offer them?",
    "Where is a boundary I need to name clearly—first to myself, and perhaps later to someone else?",
    "What part of a recent disagreement is fact, and what part is an assumption I can test with curiosity?",
    "What is one small thing I am grateful for or proud of navigating this week?",
]


@router.get("/prompts", response_model=List[str])
def get_reflection_prompts(current_user: User = Depends(get_current_user)):
    return REFLECTION_PROMPTS


@router.post("/sessions", response_model=RoomSummaryOut, status_code=status.HTTP_201_CREATED)
async def create_sanctuary_session(
    payload: SanctuarySessionCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    def _create_sync():
        title = (payload.title or "").strip() or generate_temp_room_title(
            db,
            owner_user_id=current_user.id,
            room_type="sanctuary",
            base_title="New Reflection",
        )
        room = Room(
            room_type="sanctuary",
            title=title,
            owner_user_id=current_user.id,
            ai_enabled=True,
        )
        db.add(room)
        db.flush()
        db.add(RoomParticipant(room_id=room.id, user_id=current_user.id, role="owner", ai_consent=True))
        conv = Conversation(
            room_id=room.id,
            owner_user_id=current_user.id,
            kind="sanctuary",
            title=title,
            mode=payload.mode,
        )
        db.add(conv)
        db.flush()

        initial_text = (payload.initial_message or "").strip()
        user_msg = None
        preview = ""
        if initial_text:
            user_msg = Message(
                conversation_id=conv.id,
                room_id=room.id,
                sender_user_id=current_user.id,
                sender_type="user",
                content=initial_text,
                delivery_status="delivered",
            )
            db.add(user_msg)
            db.flush()
            preview = initial_text[:90]
        else:
            welcome = (
                "Welcome to NIA — your Namastey Intelligence Assistant. This space is completely private. "
                "What's on your mind?"
            )
            if payload.starter_prompt:
                welcome = f"Let's explore this reflection prompt together: \"{payload.starter_prompt}\"\n\nTake your time—what comes to mind first?"
            db.add(
                Message(
                    conversation_id=conv.id,
                    room_id=room.id,
                    sender_user_id=None,
                    sender_type="ai",
                    content=welcome,
                    delivery_status="delivered",
                    metadata_json={"decision_type": "RESPOND", "possible_emotion": "welcoming", "confidence": 1.0},
                )
            )
            preview = welcome[:90]

        record_audit(db, action="sanctuary_session_created", target_type="room", target_id=room.id, actor_user_id=current_user.id)
        db.commit()
        db.refresh(room)
        if user_msg is not None:
            db.refresh(user_msg)
        return room, conv, user_msg, preview

    room, conv, user_msg, preview = await run_in_threadpool(_create_sync)
    ws_manager.ensure_user_joined_room(current_user.id, room.id)

    ai_pending = False
    last_message_at = room.created_at
    if user_msg is not None:
        last_message_at = user_msg.created_at
        if payload.async_ai:
            ai_pending = True
            thinking_ev = {"type": "ai_thinking", "room_id": room.id, "thinking": True}
            await ws_manager.broadcast_to_room(room.id, thinking_ev)
            await ws_manager.send_to_user(current_user.id, thinking_ev)
            spawn_harmony_background(room.id, conv.id, user_msg.id, current_user.id)
        else:
            _, _, ai_out = await _process_harmony_for_message(
                db,
                room=room,
                conv=conv,
                user_msg=user_msg,
                acting_user_id=current_user.id,
            )
            if ai_out is not None:
                preview = ai_out.content[:90]
                last_message_at = ai_out.created_at

    return RoomSummaryOut(
        id=room.id,
        room_type="sanctuary",
        title=room.title,
        conversation_id=conv.id,
        mode=conv.mode,
        is_frozen_for_safety=False,
        ai_enabled=True,
        unread_count=0,
        last_message_preview=preview,
        last_message_at=last_message_at,
        ai_pending=ai_pending,
        participants=[{"user_id": current_user.id, "display_name": "You", "online": True}],
    )


@router.get("/sessions", response_model=List[RoomSummaryOut])
def list_sanctuary_sessions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rooms = (
        db.query(Room)
        .filter(Room.room_type == "sanctuary", Room.owner_user_id == current_user.id, Room.is_active.is_(True))
        .order_by(Room.updated_at.desc())
        .all()
    )
    out: List[RoomSummaryOut] = []
    for r in rooms:
        conv = db.query(Conversation).filter(Conversation.room_id == r.id).first()
        if not conv:
            continue
        last_msg = (
            db.query(Message)
            .filter(Message.conversation_id == conv.id, Message.is_deleted.is_(False))
            .order_by(Message.created_at.desc())
            .first()
        )
        out.append(
            RoomSummaryOut(
                id=r.id,
                room_type="sanctuary",
                title=r.title,
                conversation_id=conv.id,
                mode=conv.mode,
                is_frozen_for_safety=r.is_frozen_for_safety,
                ai_enabled=r.ai_enabled,
                unread_count=0,
                last_message_preview=last_msg.content[:90] if last_msg else "",
                last_message_at=last_msg.created_at if last_msg else r.created_at,
                participants=[],
            )
        )
    return out


@router.post("/sessions/{room_id}/insights", response_model=PersonalInsightOut)
async def create_session_insight(
    room_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    def _load_sanctuary_messages():
        room = db.query(Room).filter(Room.id == room_id, Room.room_type == "sanctuary").first()
        if not room:
            raise HTTPException(status_code=404, detail="Sanctuary session not found.")
        if room.owner_user_id != current_user.id:
            record_audit(db, action="unauthorized_sanctuary_access", target_type="room", target_id=room_id, actor_user_id=current_user.id, outcome="denied")
            db.commit()
            raise HTTPException(status_code=403, detail="Private Sanctuary access denied.")

        conv = db.query(Conversation).filter(Conversation.room_id == room.id).first()
        msgs = (
            db.query(Message)
            .filter(Message.conversation_id == conv.id, Message.sender_type == "user", Message.is_deleted.is_(False))
            .order_by(Message.created_at.asc())
            .all()
        )
        if not msgs:
            raise HTTPException(status_code=400, detail="Share at least one reflection message before generating an insight.")
        return conv.id, [m.content for m in msgs]

    conv_id, msg_contents = await run_in_threadpool(_load_sanctuary_messages)
    res = await generate_sanctuary_insight(msg_contents)

    def _save_insight():
        conv = db.query(Conversation).filter(Conversation.id == conv_id).first()
        insight = PersonalInsight(
            user_id=current_user.id,
            conversation_id=conv_id,
            title=res["title"],
            summary=res["summary"],
            themes=res["themes"],
        )
        db.add(insight)
        if conv:
            conv.summary = res["summary"]
        db.commit()
        db.refresh(insight)
        return PersonalInsightOut.model_validate(insight)

    return await run_in_threadpool(_save_insight)


@router.get("/insights", response_model=List[PersonalInsightOut])
def list_insights(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = (
        db.query(PersonalInsight)
        .filter(PersonalInsight.user_id == current_user.id)
        .order_by(PersonalInsight.created_at.desc())
        .all()
    )
    return [PersonalInsightOut.model_validate(r) for r in rows]


@router.post("/checkins", response_model=CheckInOut, status_code=status.HTTP_201_CREATED)
def create_checkin(
    payload: CheckInCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ci = EmotionalCheckIn(
        user_id=current_user.id,
        mood_label=payload.mood_label.strip(),
        intensity=payload.intensity,
        energy_level=payload.energy_level,
        note=payload.note.strip(),
        tags=payload.tags,
    )
    db.add(ci)
    db.commit()
    db.refresh(ci)
    return CheckInOut.model_validate(ci)


@router.get("/checkins", response_model=List[CheckInOut])
def list_checkins(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = (
        db.query(EmotionalCheckIn)
        .filter(EmotionalCheckIn.user_id == current_user.id)
        .order_by(EmotionalCheckIn.created_at.desc())
        .limit(30)
        .all()
    )
    return [CheckInOut.model_validate(r) for r in rows]


@router.post("/journals", response_model=JournalOut, status_code=status.HTTP_201_CREATED)
async def create_journal(
    payload: JournalCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ai_refl = ""
    if payload.request_ai_reflection:
        def _compute_style_block() -> str:
            try:
                from app.ai_harmony.personality.engine import run_stage1b_realtime
                b = run_stage1b_realtime(
                    db,
                    room_type="sanctuary",
                    conversation_id=f"journal:{current_user.id}",
                    acting_user_id=current_user.id,
                    participant_ids=[current_user.id],
                    latest_message=payload.content,
                )
                return b.policy.to_prompt_block()
            except Exception:
                return ""

        style_block = await run_in_threadpool(_compute_style_block)
        ai_refl = await reflect_on_journal(payload.title, payload.content, payload.mood_tag, style_block=style_block)

    def _save_journal():
        entry = JournalEntry(
            user_id=current_user.id,
            title=payload.title.strip(),
            prompt_used=payload.prompt_used.strip(),
            content=payload.content.strip(),
            mood_tag=payload.mood_tag.strip(),
            ai_reflection=ai_refl,
            is_private=True,
        )
        db.add(entry)
        db.commit()
        db.refresh(entry)
        return JournalOut.model_validate(entry)

    return await run_in_threadpool(_save_journal)


@router.get("/journals", response_model=List[JournalOut])
def list_journals(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = (
        db.query(JournalEntry)
        .filter(JournalEntry.user_id == current_user.id)
        .order_by(JournalEntry.created_at.desc())
        .all()
    )
    return [JournalOut.model_validate(r) for r in rows]


@router.delete("/journals/{journal_id}")
def delete_journal(
    journal_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    entry = db.query(JournalEntry).filter(JournalEntry.id == journal_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="Journal entry not found.")
    if entry.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Access denied.")
    db.delete(entry)
    db.commit()
    return {"deleted": True}
