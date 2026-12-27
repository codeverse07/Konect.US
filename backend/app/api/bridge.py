from datetime import datetime, timezone
import secrets
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.ai_harmony.service import analyze_private_perspective, discover_common_ground
from app.api.deps import get_current_user, require_non_admin_user
from app.core.audit import record_audit
from app.core.database import get_db
from app.core.websocket import ws_manager
from app.models.bridge import (
    AgreementPoint,
    BridgeSession,
    Invitation,
    PrivatePerspective,
    SharedApprovedInfo,
)
from app.models.harmony import Notification
from app.models.messaging import Conversation, Message, Room, RoomParticipant
from app.models.user import Profile, User
from app.schemas.bridge import (
    AgreementConfirmRequest,
    AgreementCreateRequest,
    AgreementOut,
    BridgeCreateRequest,
    BridgeSessionOut,
    BridgeStatusAction,
    ConsentShareRequest,
    InvitationOut,
    InvitationRespondRequest,
    PrivatePerspectiveOut,
    PrivatePerspectiveUpdate,
    SharedApprovedInfoOut,
)

router = APIRouter(
    prefix="/api/bridge",
    tags=["The Bridge"],
    dependencies=[Depends(require_non_admin_user)],
)


def _user_name(db: Session, user_id: Optional[str]) -> str:
    if not user_id:
        return ""
    prof = db.query(Profile).filter(Profile.user_id == user_id).first()
    if prof:
        return prof.display_name
    u = db.query(User).filter(User.id == user_id).first()
    return u.username if u else ""


def _require_bridge_participant(db: Session, bridge_id: str, user: User) -> BridgeSession:
    bridge = db.query(BridgeSession).filter(BridgeSession.id == bridge_id).first()
    if not bridge:
        raise HTTPException(status_code=404, detail="Bridge session not found.")
    if user.id not in (bridge.creator_id, bridge.partner_id):
        record_audit(
            db,
            action="unauthorized_bridge_access",
            target_type="bridge_session",
            target_id=bridge_id,
            actor_user_id=user.id,
            outcome="denied",
        )
        db.commit()
        raise HTTPException(status_code=403, detail="You are not a participant in this Bridge session.")
    return bridge


def _serialize_bridge(db: Session, b: BridgeSession) -> BridgeSessionOut:
    shared_rows = (
        db.query(SharedApprovedInfo)
        .filter(SharedApprovedInfo.bridge_session_id == b.id, SharedApprovedInfo.revoked_at.is_(None))
        .order_by(SharedApprovedInfo.consent_granted_at.asc())
        .all()
    )
    agreement_rows = (
        db.query(AgreementPoint)
        .filter(AgreementPoint.bridge_session_id == b.id)
        .order_by(AgreementPoint.created_at.asc())
        .all()
    )
    inv_row = db.query(Invitation).filter(Invitation.bridge_session_id == b.id).order_by(Invitation.created_at.desc()).first()
    return BridgeSessionOut(
        id=b.id,
        room_id=b.room_id,
        conversation_id=b.conversation_id,
        creator_id=b.creator_id,
        creator_name=_user_name(db, b.creator_id),
        partner_id=b.partner_id,
        partner_name=_user_name(db, b.partner_id),
        title=b.title,
        topic=b.topic,
        mode=b.mode,
        status=b.status,
        common_ground_summary=b.common_ground_summary,
        common_ground_points=b.common_ground_points or [],
        creator_ready=b.creator_ready,
        partner_ready=b.partner_ready,
        outcome_summary=b.outcome_summary,
        safety_frozen=b.safety_frozen,
        invite_token=inv_row.invite_token if inv_row else "",
        shared_items=[
            SharedApprovedInfoOut(
                id=s.id,
                bridge_session_id=s.bridge_session_id,
                owner_user_id=s.owner_user_id,
                owner_name=_user_name(db, s.owner_user_id),
                approved_summary=s.approved_summary,
                shared_needs=s.shared_needs or [],
                shared_boundaries=s.shared_boundaries or [],
                consent_granted_at=s.consent_granted_at,
            )
            for s in shared_rows
        ],
        agreements=[
            AgreementOut(
                id=a.id,
                bridge_session_id=a.bridge_session_id,
                proposed_by_user_id=a.proposed_by_user_id,
                proposed_by_ai=a.proposed_by_ai,
                text=a.text,
                status=a.status,
                creator_confirmed=a.creator_confirmed,
                partner_confirmed=a.partner_confirmed,
                created_at=a.created_at,
            )
            for a in agreement_rows
        ],
        created_at=b.created_at,
        updated_at=b.updated_at,
    )


@router.post("/sessions", response_model=BridgeSessionOut, status_code=status.HTTP_201_CREATED)
async def create_bridge_session(
    payload: BridgeCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    def _create_sync():
        ident = (payload.invitee_identifier or "").lower().strip()
        invitee = None
        if ident:
            invitee = (
                db.query(User)
                .filter(((User.email == ident) | (User.username == ident)), User.is_deleted.is_(False))
                .first()
            )
            if invitee and invitee.id == current_user.id:
                raise HTTPException(status_code=400, detail="You cannot invite yourself to a Bridge session.")

        room = Room(room_type="bridge", title=payload.title.strip(), owner_user_id=current_user.id, ai_enabled=True)
        db.add(room)
        db.flush()
        db.add(RoomParticipant(room_id=room.id, user_id=current_user.id, role="owner", ai_consent=True))

        conv = Conversation(room_id=room.id, kind="bridge_shared", title=payload.title.strip(), mode=payload.mode)
        db.add(conv)
        db.flush()

        bridge = BridgeSession(
            room_id=room.id,
            conversation_id=conv.id,
            creator_id=current_user.id,
            partner_id=invitee.id if invitee else None,
            title=payload.title.strip(),
            topic=payload.topic.strip(),
            mode=payload.mode,
            status="invited",
        )
        db.add(bridge)
        db.flush()

        # Initialize creator's isolated private perspective space
        db.add(PrivatePerspective(bridge_session_id=bridge.id, user_id=current_user.id))

        inv = Invitation(
            bridge_session_id=bridge.id,
            inviter_id=current_user.id,
            invitee_id=invitee.id if invitee else None,
            invitee_email=invitee.email if invitee else (ident or "shareable-link"),
            message=payload.invitation_message.strip(),
            invite_token=secrets.token_urlsafe(12),
            status="pending",
        )
        db.add(inv)

        invite_notif_data = None
        if invitee:
            invite_notif = Notification(
                user_id=invitee.id,
                kind="invitation",
                title=f"Bridge Invitation from {_user_name(db, current_user.id)}",
                body=f"You've been invited to \"{bridge.title}\" ({bridge.mode} mode).",
                link_url=f"/bridge?session={bridge.id}",
            )
            db.add(invite_notif)
            invite_notif_data = {"title": invite_notif.title, "body": invite_notif.body}

        record_audit(db, action="bridge_created", target_type="bridge_session", target_id=bridge.id, actor_user_id=current_user.id)
        db.commit()
        db.refresh(bridge)
        return (
            _serialize_bridge(db, bridge),
            bridge.id,
            bridge.room_id,
            bridge.status,
            invitee.id if invitee else None,
            invite_notif_data,
        )

    out, bridge_id, room_id, bridge_status, invitee_id, invite_notif_data = await run_in_threadpool(_create_sync)
    ws_manager.ensure_user_joined_room(current_user.id, room_id)
    if invitee_id:
        ws_manager.ensure_user_joined_room(invitee_id, room_id)
        if invite_notif_data:
            await ws_manager.send_to_user(
                invitee_id,
                {"type": "notification", "kind": "invitation", "title": invite_notif_data["title"], "body": invite_notif_data["body"], "bridge_id": bridge_id, "room_id": room_id},
            )
        await ws_manager.send_to_user(
            invitee_id,
            {"type": "bridge_update", "bridge_id": bridge_id, "room_id": room_id, "status": bridge_status, "actor_user_id": current_user.id},
        )
    return out


@router.get("/sessions", response_model=List[BridgeSessionOut])
def list_my_bridges(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = (
        db.query(BridgeSession)
        .filter((BridgeSession.creator_id == current_user.id) | (BridgeSession.partner_id == current_user.id))
        .order_by(BridgeSession.updated_at.desc())
        .all()
    )
    return [_serialize_bridge(db, b) for b in rows]


@router.get("/sessions/{bridge_id}", response_model=BridgeSessionOut)
def get_bridge_session(
    bridge_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    bridge = _require_bridge_participant(db, bridge_id, current_user)
    return _serialize_bridge(db, bridge)


@router.get("/invitations", response_model=List[InvitationOut])
def list_my_invitations(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    invs = (
        db.query(Invitation)
        .filter(
            (Invitation.invitee_id == current_user.id)
            | (Invitation.invitee_email == current_user.email)
            | (Invitation.inviter_id == current_user.id)
        )
        .order_by(Invitation.created_at.desc())
        .all()
    )
    out: List[InvitationOut] = []
    for inv in invs:
        b = db.query(BridgeSession).filter(BridgeSession.id == inv.bridge_session_id).first()
        out.append(
            InvitationOut(
                id=inv.id,
                bridge_session_id=inv.bridge_session_id,
                bridge_title=b.title if b else "",
                bridge_mode=b.mode if b else "understand",
                bridge_topic=b.topic if b else "",
                inviter_id=inv.inviter_id,
                inviter_name=_user_name(db, inv.inviter_id),
                invitee_id=inv.invitee_id,
                invitee_email=inv.invitee_email,
                invite_token=inv.invite_token,
                message=inv.message,
                status=inv.status,
                created_at=inv.created_at,
                responded_at=inv.responded_at,
            )
        )
    return out


@router.post("/invitations/{invitation_id}/respond", response_model=BridgeSessionOut)
async def respond_to_invitation(
    invitation_id: str,
    payload: InvitationRespondRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    def _respond_sync():
        inv = db.query(Invitation).filter(Invitation.id == invitation_id).first()
        if not inv:
            raise HTTPException(status_code=404, detail="Invitation not found.")
        if inv.invitee_id not in (None, current_user.id) and inv.invitee_email != current_user.email:
            raise HTTPException(status_code=403, detail="This invitation is not addressed to you.")
        if inv.status != "pending":
            raise HTTPException(status_code=400, detail=f"Invitation already {inv.status}.")

        bridge = db.query(BridgeSession).filter(BridgeSession.id == inv.bridge_session_id).first()
        if not bridge:
            raise HTTPException(status_code=404, detail="Bridge session not found.")

        inv.invitee_id = current_user.id
        inv.responded_at = datetime.now(timezone.utc)

        notif_data = None
        if payload.action == "decline":
            inv.status = "declined"
            bridge.status = "declined"
            notif_to_send = Notification(
                user_id=bridge.creator_id,
                kind="bridge_update",
                title="Bridge Invitation Declined",
                body=f"{_user_name(db, current_user.id)} declined the invitation to \"{bridge.title}\".",
                link_url=f"/bridge?session={bridge.id}",
            )
            db.add(notif_to_send)
            notif_data = {"title": notif_to_send.title, "body": notif_to_send.body}
        else:
            inv.status = "accepted"
            bridge.partner_id = current_user.id
            bridge.status = "private_intake"
            # Add partner to room participants and create their isolated PrivatePerspective space
            existing_rp = (
                db.query(RoomParticipant)
                .filter(RoomParticipant.room_id == bridge.room_id, RoomParticipant.user_id == current_user.id)
                .first()
            )
            if not existing_rp:
                db.add(RoomParticipant(room_id=bridge.room_id, user_id=current_user.id, role="participant", ai_consent=True))
            existing_pp = (
                db.query(PrivatePerspective)
                .filter(PrivatePerspective.bridge_session_id == bridge.id, PrivatePerspective.user_id == current_user.id)
                .first()
            )
            if not existing_pp:
                db.add(PrivatePerspective(bridge_session_id=bridge.id, user_id=current_user.id))

            notif_to_send = Notification(
                user_id=bridge.creator_id,
                kind="bridge_update",
                title="Bridge Invitation Accepted",
                body=f"{_user_name(db, current_user.id)} accepted \"{bridge.title}\". Both private spaces are open.",
                link_url=f"/bridge?session={bridge.id}",
            )
            db.add(notif_to_send)
            notif_data = {"title": notif_to_send.title, "body": notif_to_send.body}

        record_audit(db, action=f"invitation_{payload.action}", target_type="bridge_session", target_id=bridge.id, actor_user_id=current_user.id)
        db.commit()
        db.refresh(bridge)
        return (
            _serialize_bridge(db, bridge),
            bridge.id,
            bridge.room_id,
            bridge.creator_id,
            inv.id,
            bridge.status,
            notif_data,
        )

    out, bridge_id, room_id, creator_id, inv_id, bridge_status, notif_data = await run_in_threadpool(_respond_sync)
    ws_manager.ensure_user_joined_room(current_user.id, room_id)
    ws_manager.ensure_user_joined_room(creator_id, room_id)

    # Notify AFTER commit so real-time reloads immediately fetch accepted invitation & new participant
    update_ev = {
        "type": "bridge_update",
        "bridge_id": bridge_id,
        "room_id": room_id,
        "invitation_id": inv_id,
        "action": payload.action,
        "status": bridge_status,
        "title": notif_data["title"] if notif_data else "",
        "actor_user_id": current_user.id,
    }
    await ws_manager.send_to_user(creator_id, update_ev)
    await ws_manager.send_to_user(current_user.id, update_ev)
    if notif_data:
        await ws_manager.send_to_user(
            creator_id,
            {"type": "notification", "kind": "bridge_update", "title": notif_data["title"], "body": notif_data["body"], "bridge_id": bridge_id},
        )
    return out


@router.post("/join/{invite_token}", response_model=BridgeSessionOut)
async def join_bridge_by_token(
    invite_token: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    def _join_sync():
        inv = db.query(Invitation).filter(Invitation.invite_token == invite_token.strip()).first()
        if not inv:
            raise HTTPException(status_code=404, detail="Invite link or code is invalid or expired.")
        bridge = db.query(BridgeSession).filter(BridgeSession.id == inv.bridge_session_id).first()
        if not bridge:
            raise HTTPException(status_code=404, detail="Bridge session not found.")
        if bridge.creator_id == current_user.id:
            return _serialize_bridge(db, bridge), None
        if bridge.partner_id and bridge.partner_id != current_user.id:
            raise HTTPException(status_code=403, detail="This Bridge session already has two participants.")

        inv.invitee_id = current_user.id
        inv.status = "accepted"
        inv.responded_at = datetime.now(timezone.utc)
        bridge.partner_id = current_user.id
        if bridge.status == "invited":
            bridge.status = "private_intake"

        if not db.query(RoomParticipant).filter(RoomParticipant.room_id == bridge.room_id, RoomParticipant.user_id == current_user.id).first():
            db.add(RoomParticipant(room_id=bridge.room_id, user_id=current_user.id, role="participant", ai_consent=True))
        if not db.query(PrivatePerspective).filter(PrivatePerspective.bridge_session_id == bridge.id, PrivatePerspective.user_id == current_user.id).first():
            db.add(PrivatePerspective(bridge_session_id=bridge.id, user_id=current_user.id))

        notif = Notification(
            user_id=bridge.creator_id,
            kind="bridge_update",
            title="Partner Joined Your Conversation",
            body=f"{_user_name(db, current_user.id)} joined \"{bridge.title}\".",
            link_url=f"/bridge?session={bridge.id}",
        )
        db.add(notif)
        record_audit(db, action="bridge_joined_via_link", target_type="bridge_session", target_id=bridge.id, actor_user_id=current_user.id)
        db.commit()
        db.refresh(bridge)
        return (
            _serialize_bridge(db, bridge),
            {
                "bridge_id": bridge.id,
                "room_id": bridge.room_id,
                "creator_id": bridge.creator_id,
                "status": bridge.status,
                "title": notif.title,
                "body": notif.body,
            },
        )

    out, join_meta = await run_in_threadpool(_join_sync)
    if join_meta is not None:
        ws_manager.ensure_user_joined_room(current_user.id, join_meta["room_id"])
        ws_manager.ensure_user_joined_room(join_meta["creator_id"], join_meta["room_id"])
        join_ev = {
            "type": "bridge_update",
            "bridge_id": join_meta["bridge_id"],
            "room_id": join_meta["room_id"],
            "status": join_meta["status"],
            "title": join_meta["title"],
            "actor_user_id": current_user.id,
        }
        await ws_manager.send_to_user(join_meta["creator_id"], join_ev)
        await ws_manager.send_to_user(current_user.id, join_ev)
        await ws_manager.send_to_user(
            join_meta["creator_id"],
            {"type": "notification", "kind": "bridge_update", "title": join_meta["title"], "body": join_meta["body"], "bridge_id": join_meta["bridge_id"]},
        )
    return out


@router.get("/sessions/{bridge_id}/private", response_model=PrivatePerspectiveOut)
def get_my_private_perspective(
    bridge_id: str,
    user_id: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    CRITICAL PRIVACY BOUNDARY:
    Returns ONLY current_user's own PrivatePerspective.
    If a caller passes ?user_id=<someone_else>, immediately reject with 403 and log an AuditLog entry!
    """
    bridge = _require_bridge_participant(db, bridge_id, current_user)
    if user_id and user_id != current_user.id:
        record_audit(
            db,
            action="private_perspective_exfiltration_attempt",
            target_type="private_perspective",
            target_id=f"{bridge_id}:{user_id}",
            actor_user_id=current_user.id,
            outcome="denied",
        )
        db.commit()
        raise HTTPException(
            status_code=403,
            detail="Privacy violation blocked: you cannot view another participant's private perspective.",
        )

    persp = (
        db.query(PrivatePerspective)
        .filter(PrivatePerspective.bridge_session_id == bridge.id, PrivatePerspective.user_id == current_user.id)
        .first()
    )
    if not persp:
        persp = PrivatePerspective(bridge_session_id=bridge.id, user_id=current_user.id)
        db.add(persp)
        db.commit()
        db.refresh(persp)
    return PrivatePerspectiveOut.model_validate(persp)


@router.put("/sessions/{bridge_id}/private", response_model=PrivatePerspectiveOut)
async def update_my_private_perspective(
    bridge_id: str,
    payload: PrivatePerspectiveUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    def _prepare_private_sync():
        bridge = _require_bridge_participant(db, bridge_id, current_user)
        persp = (
            db.query(PrivatePerspective)
            .filter(PrivatePerspective.bridge_session_id == bridge.id, PrivatePerspective.user_id == current_user.id)
            .first()
        )
        if not persp:
            persp = PrivatePerspective(bridge_session_id=bridge.id, user_id=current_user.id)
            db.add(persp)
            db.flush()

        persp.raw_narrative = payload.raw_narrative.strip()
        persp.feelings_stated = payload.feelings_stated.strip()
        persp.core_needs = payload.core_needs.strip()

        style_block = ""
        if payload.ask_ai_coach:
            try:
                from app.ai_harmony.personality.engine import run_stage1b_realtime
                b = run_stage1b_realtime(
                    db,
                    room_type="sanctuary",
                    conversation_id=f"bridge_private:{bridge.id}:{current_user.id}",
                    acting_user_id=current_user.id,
                    participant_ids=[current_user.id],
                    latest_message=persp.raw_narrative,
                )
                style_block = b.policy.to_prompt_block()
            except Exception:
                style_block = ""
        if not payload.ask_ai_coach:
            if bridge.status == "invited":
                bridge.status = "private_intake"
            db.commit()
            db.refresh(persp)
            return None, PrivatePerspectiveOut.model_validate(persp)
        return (
            bridge.id,
            persp.id,
            persp.raw_narrative,
            persp.feelings_stated,
            persp.core_needs,
            bridge.mode,
            style_block,
        ), None

    coach_args, immediate_out = await run_in_threadpool(_prepare_private_sync)
    if immediate_out is not None:
        return immediate_out

    b_id, p_id, raw_narrative, feelings_stated, core_needs, bridge_mode, style_block = coach_args
    analysis = await analyze_private_perspective(
        raw_narrative, feelings_stated, core_needs, bridge_mode, style_block=style_block
    )

    def _save_private_coach_sync():
        bridge = db.query(BridgeSession).filter(BridgeSession.id == b_id).first()
        persp = db.query(PrivatePerspective).filter(PrivatePerspective.id == p_id).first()
        persp.ai_identified_concerns = analysis["concerns"]
        persp.ai_neutral_reframe = analysis["neutral_reframe"]
        persp.ai_confidence = analysis["confidence"]
        notes = list(persp.private_notes or [])
        notes.append({
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "concerns": analysis["concerns"],
            "reframe": analysis["neutral_reframe"],
            "provider": analysis["provider"],
        })
        persp.private_notes = notes[-10:]
        if bridge and bridge.status == "invited":
            bridge.status = "private_intake"
        db.commit()
        db.refresh(persp)
        return PrivatePerspectiveOut.model_validate(persp)

    return await run_in_threadpool(_save_private_coach_sync)


@router.post("/sessions/{bridge_id}/share", response_model=BridgeSessionOut)
async def approve_and_share_perspective(
    bridge_id: str,
    payload: ConsentShareRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Explicit Consent Gate: ONLY user-approved text moves from Private to SharedApprovedInfo.
    """
    def _prepare_share_sync():
        bridge = _require_bridge_participant(db, bridge_id, current_user)
        if bridge.safety_frozen:
            raise HTTPException(status_code=423, detail="Bridge session is frozen for safety review.")

        # Revoke prior shared item from this user in this session so latest approved version is active
        (
            db.query(SharedApprovedInfo)
            .filter(
                SharedApprovedInfo.bridge_session_id == bridge.id,
                SharedApprovedInfo.owner_user_id == current_user.id,
                SharedApprovedInfo.revoked_at.is_(None),
            )
            .update({"revoked_at": datetime.now(timezone.utc)}, synchronize_session=False)
        )

        shared = SharedApprovedInfo(
            bridge_session_id=bridge.id,
            owner_user_id=current_user.id,
            approved_summary=payload.approved_summary.strip(),
            shared_needs=[n.strip() for n in payload.shared_needs if n.strip()],
            shared_boundaries=[b.strip() for b in payload.shared_boundaries if b.strip()],
        )
        db.add(shared)
        db.flush()

        if current_user.id == bridge.creator_id:
            bridge.creator_ready = payload.ready_for_shared_room
        elif current_user.id == bridge.partner_id:
            bridge.partner_ready = payload.ready_for_shared_room

        # Check if both participants have now consented to share
        active_shared = (
            db.query(SharedApprovedInfo)
            .filter(SharedApprovedInfo.bridge_session_id == bridge.id, SharedApprovedInfo.revoked_at.is_(None))
            .all()
        )
        if bridge.creator_ready and bridge.partner_ready and len(active_shared) >= 2:
            return (
                bridge.id,
                bridge.topic,
                bridge.mode,
                [
                    {"approved_summary": s.approved_summary, "shared_needs": s.shared_needs}
                    for s in active_shared
                ],
                None,
            )

        if bridge.status in ("invited", "private_intake"):
            bridge.status = "consent_review"
        record_audit(
            db,
            action="bridge_perspective_shared_with_consent",
            target_type="bridge_session",
            target_id=bridge.id,
            actor_user_id=current_user.id,
        )
        db.commit()
        db.refresh(bridge)
        return (
            bridge.id,
            bridge.topic,
            bridge.mode,
            None,
            (
                _serialize_bridge(db, bridge),
                bridge.room_id,
                bridge.status,
                bridge.creator_id,
                bridge.partner_id,
            ),
        )

    b_id, b_topic, b_mode, shared_payload, immediate = await run_in_threadpool(_prepare_share_sync)
    cg = None
    if shared_payload is not None:
        cg = await discover_common_ground(shared_payload, b_topic, b_mode)

        def _finalize_shared_sync():
            bridge = db.query(BridgeSession).filter(BridgeSession.id == b_id).first()
            bridge.status = "active_shared"
            bridge.common_ground_points = cg["common_ground_points"]
            bridge.common_ground_summary = cg["summary"]

            # Post opening AI Harmony shared-space welcome strictly from consented shared summaries
            existing_ai_open = (
                db.query(Message)
                .filter(Message.conversation_id == bridge.conversation_id, Message.sender_type == "ai")
                .first()
            )
            ai_open_msg = None
            if not existing_ai_open:
                opening = (
                    f"Welcome to the shared Bridge space for \"{bridge.title}\" ({bridge.mode.title()} mode).\n\n"
                    f"Based strictly on what each of you chose to share, here is an initial common foundation:\n"
                    + "\n".join(f"• {pt}" for pt in bridge.common_ground_points)
                    + "\n\nRemember: you control what you share, and I will step back silently whenever your conversation flows naturally."
                )
                ai_open_msg = Message(
                    conversation_id=bridge.conversation_id,
                    room_id=bridge.room_id,
                    sender_type="ai",
                    content=opening,
                    delivery_status="delivered",
                    metadata_json={
                        "decision_type": "RESPOND",
                        "common_ground_candidates": bridge.common_ground_points,
                        "possible_emotion": "collaborative readiness",
                        "confidence": 0.85,
                    },
                )
                db.add(ai_open_msg)

            record_audit(
                db,
                action="bridge_perspective_shared_with_consent",
                target_type="bridge_session",
                target_id=bridge.id,
                actor_user_id=current_user.id,
            )
            db.commit()
            db.refresh(bridge)
            ai_open_out = None
            if ai_open_msg is not None:
                from app.api.messaging import serialize_message
                db.refresh(ai_open_msg)
                ai_open_out = serialize_message(db, ai_open_msg)
            return (
                _serialize_bridge(db, bridge),
                bridge.room_id,
                bridge.status,
                bridge.creator_id,
                bridge.partner_id,
                ai_open_out,
            )

        out, room_id, bridge_status, creator_id, partner_id, ai_open_out = await run_in_threadpool(_finalize_shared_sync)
    else:
        out, room_id, bridge_status, creator_id, partner_id = immediate
        ai_open_out = None

    if ai_open_out is not None:
        await ws_manager.broadcast_to_room(
            room_id,
            {"type": "message", "room_id": room_id, "message": ai_open_out.model_dump(mode="json")},
        )

    await ws_manager.broadcast_to_room(
        room_id,
        {"type": "bridge_update", "bridge_id": b_id, "room_id": room_id, "status": bridge_status, "actor_user_id": current_user.id},
    )
    for uid in {creator_id, partner_id}:
        if uid:
            await ws_manager.send_to_user(
                uid,
                {"type": "bridge_update", "bridge_id": b_id, "room_id": room_id, "status": bridge_status, "actor_user_id": current_user.id},
            )
    return out


@router.post("/sessions/{bridge_id}/agreements", response_model=AgreementOut, status_code=status.HTTP_201_CREATED)
async def propose_agreement(
    bridge_id: str,
    payload: AgreementCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    def _propose_sync():
        bridge = _require_bridge_participant(db, bridge_id, current_user)
        is_creator = current_user.id == bridge.creator_id
        ag = AgreementPoint(
            bridge_session_id=bridge.id,
            proposed_by_user_id=current_user.id,
            proposed_by_ai=False,
            text=payload.text.strip(),
            status="proposed",
            creator_confirmed=is_creator,
            partner_confirmed=not is_creator,
        )
        db.add(ag)
        db.commit()
        db.refresh(ag)
        return (
            bridge.id,
            bridge.room_id,
            AgreementOut(
                id=ag.id,
                bridge_session_id=ag.bridge_session_id,
                proposed_by_user_id=ag.proposed_by_user_id,
                proposed_by_ai=ag.proposed_by_ai,
                text=ag.text,
                status=ag.status,
                creator_confirmed=ag.creator_confirmed,
                partner_confirmed=ag.partner_confirmed,
                created_at=ag.created_at,
            ),
        )

    b_id, room_id, out = await run_in_threadpool(_propose_sync)
    await ws_manager.broadcast_to_room(room_id, {"type": "bridge_update", "bridge_id": b_id, "room_id": room_id, "actor_user_id": current_user.id})
    return out


@router.post("/sessions/{bridge_id}/agreements/{agreement_id}/confirm", response_model=AgreementOut)
async def confirm_agreement(
    bridge_id: str,
    agreement_id: str,
    payload: AgreementConfirmRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    def _confirm_sync():
        bridge = _require_bridge_participant(db, bridge_id, current_user)
        ag = db.query(AgreementPoint).filter(AgreementPoint.id == agreement_id, AgreementPoint.bridge_session_id == bridge.id).first()
        if not ag:
            raise HTTPException(status_code=404, detail="Agreement point not found.")

        if payload.status == "unresolved":
            ag.status = "unresolved"
        else:
            if current_user.id == bridge.creator_id:
                ag.creator_confirmed = True
            elif current_user.id == bridge.partner_id:
                ag.partner_confirmed = True
            # An agreement is recorded as 'agreed' ONLY with explicit confirmation from BOTH participants!
            if ag.creator_confirmed and ag.partner_confirmed:
                ag.status = "agreed"

        db.commit()
        db.refresh(ag)
        return (
            bridge.id,
            bridge.room_id,
            AgreementOut(
                id=ag.id,
                bridge_session_id=ag.bridge_session_id,
                proposed_by_user_id=ag.proposed_by_user_id,
                proposed_by_ai=ag.proposed_by_ai,
                text=ag.text,
                status=ag.status,
                creator_confirmed=ag.creator_confirmed,
                partner_confirmed=ag.partner_confirmed,
                created_at=ag.created_at,
            ),
        )

    b_id, room_id, out = await run_in_threadpool(_confirm_sync)
    await ws_manager.broadcast_to_room(room_id, {"type": "bridge_update", "bridge_id": b_id, "room_id": room_id, "actor_user_id": current_user.id})
    return out


@router.post("/sessions/{bridge_id}/status", response_model=BridgeSessionOut)
async def update_bridge_status(
    bridge_id: str,
    payload: BridgeStatusAction,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    def _status_sync():
        bridge = _require_bridge_participant(db, bridge_id, current_user)
        sys_msg = None
        if payload.action == "pause":
            bridge.status = "paused"
        elif payload.action == "resume":
            if bridge.safety_frozen:
                raise HTTPException(status_code=423, detail="Cannot resume a session frozen for safety review.")
            bridge.status = "active_shared" if (bridge.creator_ready and bridge.partner_ready) else "private_intake"
        elif payload.action in ("conclude", "terminate"):
            bridge.status = "terminated" if payload.action == "terminate" else "concluded"
            bridge.concluded_at = datetime.now(timezone.utc)
            if payload.outcome_summary:
                bridge.outcome_summary = payload.outcome_summary.strip()
            room = db.query(Room).filter(Room.id == bridge.room_id).first()
            if room:
                meta = dict(room.metadata_json or {})
                meta["terminated"] = True
                meta["terminated_at"] = datetime.now(timezone.utc).isoformat()
                meta["terminated_by"] = current_user.id
                room.metadata_json = meta
            sys_msg = Message(
                conversation_id=bridge.conversation_id,
                room_id=bridge.room_id,
                sender_type="system",
                content=f"Shared conversation ended by {_user_name(db, current_user.id)}. This session is now closed and read-only.",
                delivery_status="delivered",
            )
            db.add(sys_msg)
            db.flush()
        elif payload.action == "mark_unresolved":
            bridge.status = "unresolved"
            bridge.concluded_at = datetime.now(timezone.utc)
            if payload.outcome_summary:
                bridge.outcome_summary = payload.outcome_summary.strip()
        elif payload.action == "leave":
            rp = (
                db.query(RoomParticipant)
                .filter(RoomParticipant.room_id == bridge.room_id, RoomParticipant.user_id == current_user.id)
                .first()
            )
            if rp:
                rp.left_at = datetime.now(timezone.utc)
            bridge.status = "unresolved"

        record_audit(db, action=f"bridge_{payload.action}", target_type="bridge_session", target_id=bridge.id, actor_user_id=current_user.id)
        db.commit()
        db.refresh(bridge)
        sys_out = None
        if sys_msg:
            from app.api.messaging import serialize_message
            sys_out = serialize_message(db, sys_msg)
        return (
            _serialize_bridge(db, bridge),
            bridge.id,
            bridge.room_id,
            bridge.status,
            bridge.creator_id,
            bridge.partner_id,
            sys_out,
        )

    out, b_id, room_id, bridge_status, creator_id, partner_id, sys_out = await run_in_threadpool(_status_sync)
    if sys_out:
        await ws_manager.broadcast_to_room(
            room_id,
            {"type": "message", "room_id": room_id, "message": sys_out.model_dump(mode="json")},
        )
    status_ev = {"type": "bridge_update", "bridge_id": b_id, "room_id": room_id, "status": bridge_status, "actor_user_id": current_user.id}
    await ws_manager.broadcast_to_room(room_id, status_ev)
    for uid in {creator_id, partner_id}:
        if uid:
            await ws_manager.send_to_user(uid, status_ev)
    if payload.action in ("conclude", "terminate"):
        await ws_manager.broadcast_to_room(
            room_id,
            {"type": "session_terminated", "room_id": room_id, "bridge_id": b_id, "status": bridge_status, "actor_user_id": current_user.id},
        )
    return out
