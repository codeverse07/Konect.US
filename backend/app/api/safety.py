from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.deps import get_current_user
from app.core.audit import record_audit
from app.core.database import get_db
from app.core.websocket import ws_manager
from app.models.bridge import BridgeSession
from app.models.harmony import SafetyReport
from app.models.messaging import Room
from app.models.user import User
from app.schemas.harmony import SafetyReportCreate

router = APIRouter(prefix="/api/safety", tags=["Safety & Human Support"])

SUPPORT_RESOURCES = [
    {
        "title": "India Help & Safety Directory — Launching Soon",
        "contact": "We are underway building this",
        "url": "",
        "description": (
            "We are underway partnering with India-based support and mediation resources to launch localized "
            "assistance directly inside Konect.US soon."
        ),
    },
    {
        "title": "Conversation Safety Pause",
        "contact": "Available anytime inside any shared chat",
        "url": "",
        "description": (
            "If an interaction ever feels uncomfortable, you can pause or end the conversation immediately. "
            "Your private notes remain strictly isolated."
        ),
    },
]


@router.get("/resources")
def get_support_resources():
    return {
        "status": "underway",
        "region": "India",
        "headline": "India Help & Safety Support — Launching Soon",
        "disclaimer": (
            "We are underway setting up dedicated India-based support and safety resources for Konect.US. "
            "Konect.US is a communication platform, not a medical or emergency service. If you are in immediate "
            "danger, please reach out to local authorities or someone you trust."
        ),
        "resources": SUPPORT_RESOURCES,
    }


@router.post("/reports", status_code=status.HTTP_201_CREATED)
async def submit_safety_report(
    payload: SafetyReportCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    def _persist_report():
        report = SafetyReport(
            reporter_user_id=current_user.id,
            reported_user_id=payload.reported_user_id,
            room_id=payload.room_id,
            bridge_session_id=payload.bridge_session_id,
            category=payload.category,
            severity=payload.severity,
            description=payload.description.strip(),
            status="escalated" if payload.severity in ("high", "critical") or payload.category == "human_escalation" else "open",
        )
        db.add(report)

        frozen_room_id = None
        if payload.freeze_session:
            if payload.room_id:
                room = db.query(Room).filter(Room.id == payload.room_id).first()
                if room:
                    room.is_frozen_for_safety = True
                    frozen_room_id = room.id
            if payload.bridge_session_id:
                bridge = db.query(BridgeSession).filter(BridgeSession.id == payload.bridge_session_id).first()
                if bridge:
                    bridge.safety_frozen = True
                    bridge.status = "escalated"
                    room = db.query(Room).filter(Room.id == bridge.room_id).first()
                    if room:
                        room.is_frozen_for_safety = True
                        frozen_room_id = room.id

        record_audit(
            db,
            action="safety_report_submitted",
            target_type="safety_report",
            target_id=report.id,
            actor_user_id=current_user.id,
            outcome="escalated",
            details={"category": payload.category, "severity": payload.severity},
        )
        db.commit()
        db.refresh(report)
        admin_ids = [
            adm.id
            for adm in db.query(User.id)
            .filter(User.is_admin.is_(True), User.is_active.is_(True), User.is_deleted.is_(False))
            .all()
        ]
        response_data = {
            "id": report.id,
            "status": report.status,
            "category": report.category,
            "severity": report.severity,
            "created_at": report.created_at,
            "resources": SUPPORT_RESOURCES,
        }
        return response_data, frozen_room_id, admin_ids

    response_data, frozen_room_id, admin_ids = await run_in_threadpool(_persist_report)

    if frozen_room_id:
        await ws_manager.broadcast_to_room(
            frozen_room_id,
            {"type": "safety_freeze", "room_id": frozen_room_id, "reason": "Session paused for safety / human support."},
        )
    for adm_id in admin_ids:
        await ws_manager.send_to_user(
            adm_id,
            {"type": "notification", "kind": "safety", "title": "New Safety Report", "report_id": response_data["id"]},
        )
    return response_data


@router.get("/reports")
def list_my_reports(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = (
        db.query(SafetyReport)
        .filter(SafetyReport.reporter_user_id == current_user.id)
        .order_by(SafetyReport.created_at.desc())
        .all()
    )
    return [
        {
            "id": r.id,
            "category": r.category,
            "severity": r.severity,
            "description": r.description,
            "status": r.status,
            "room_id": r.room_id,
            "bridge_session_id": r.bridge_session_id,
            "created_at": r.created_at,
        }
        for r in rows
    ]
