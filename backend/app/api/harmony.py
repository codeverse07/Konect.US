from typing import Dict, List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.ai_harmony.providers import provider_router
from app.api.deps import get_current_user, require_room_access
from app.core.database import get_db
from app.models.harmony import AIIntervention, AgentExecution, AgentMessage, Feedback, Task
from app.models.user import User
from app.schemas.harmony import FeedbackCreate

router = APIRouter(prefix="/api/harmony", tags=["AI Harmony Intelligence"])


@router.get("/provider-status")
async def get_provider_status(current_user: User = Depends(get_current_user)):
    return await provider_router.status()


@router.get("/rooms/{room_id}/interventions")
def list_room_interventions(
    room_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_room_access(db, room_id, current_user)
    interventions = (
        db.query(AIIntervention)
        .filter(AIIntervention.room_id == room_id)
        .order_by(AIIntervention.created_at.desc())
        .limit(40)
        .all()
    )
    out = []
    for iv in interventions:
        execs = db.query(AgentExecution).filter(AgentExecution.intervention_id == iv.id).all()
        msgs = db.query(AgentMessage).filter(AgentMessage.intervention_id == iv.id).all()
        tasks = db.query(Task).filter(Task.intervention_id == iv.id).all()
        safe_trace = dict(iv.trace_json or {})
        if isinstance(safe_trace.get("personality"), dict):
            safe_p = dict(safe_trace["personality"])
            safe_p.pop("llm_understanding_snapshot", None)
            safe_trace["personality"] = safe_p
        out.append({
            "id": iv.id,
            "gate_route": iv.gate_route,
            "decision_type": iv.decision_type,
            "reason": iv.reason,
            "possible_emotion": iv.possible_emotion,
            "confidence": iv.confidence,
            "evidence": iv.evidence,
            "alternative_interpretation": iv.alternative_interpretation,
            "recommended_action": iv.recommended_action,
            "provider_used": iv.provider_used,
            "model_used": iv.model_used,
            "latency_ms": iv.latency_ms,
            "token_count": iv.token_count,
            "retry_count": iv.retry_count,
            "validation_passed": iv.validation_passed,
            "selected_agents": iv.selected_agents,
            "trace_json": safe_trace,
            "created_at": iv.created_at,
            "executions": [
                {
                    "agent_name": e.agent_name,
                    "stage": e.stage,
                    "status": e.status,
                    "confidence": e.confidence,
                    "duration_ms": e.duration_ms,
                }
                for e in execs
            ],
            "agent_messages": [
                {
                    "from_agent": m.from_agent,
                    "to_agent": m.to_agent,
                    "message_type": m.message_type,
                    "payload_json": m.payload_json,
                }
                for m in msgs
            ],
            "tasks": [
                {"assigned_agent": t.assigned_agent, "objective": t.objective, "status": t.status}
                for t in tasks
            ],
        })
    return out


@router.get("/telemetry/summary")
def get_telemetry_summary(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Aggregated telemetry across rooms the current user participates in."""
    from app.models.messaging import RoomParticipant

    my_room_ids = [
        rp.room_id
        for rp in db.query(RoomParticipant).filter(RoomParticipant.user_id == current_user.id).all()
    ]
    if not my_room_ids:
        return {
            "total_evaluated_turns": 0,
            "spoken_interventions": 0,
            "deliberate_silence_count": 0,
            "escalations": 0,
            "avg_latency_ms": 0,
            "total_tokens": 0,
            "retry_count": 0,
            "helpful_rate": None,
        }

    ivs = db.query(AIIntervention).filter(AIIntervention.room_id.in_(my_room_ids)).all()
    total = len(ivs)
    spoken = sum(1 for i in ivs if i.decision_type in ("RESPOND", "SUGGEST"))
    silence = sum(1 for i in ivs if i.decision_type in ("SILENCE", "WAIT"))
    esc = sum(1 for i in ivs if i.decision_type == "ESCALATE")
    avg_lat = int(sum(i.latency_ms for i in ivs) / total) if total else 0
    tokens = sum(i.token_count for i in ivs)
    retries = sum(i.retry_count for i in ivs)

    fb = db.query(Feedback).filter(Feedback.user_id == current_user.id).all()
    helpful_rate = round(sum(1 for f in fb if f.helpful) / len(fb), 2) if fb else None

    return {
        "total_evaluated_turns": total,
        "spoken_interventions": spoken,
        "deliberate_silence_count": silence,
        "escalations": esc,
        "avg_latency_ms": avg_lat,
        "total_tokens": tokens,
        "retry_count": retries,
        "helpful_rate": helpful_rate,
    }


@router.post("/feedback", status_code=status.HTTP_201_CREATED)
def submit_feedback(
    payload: FeedbackCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    iv = db.query(AIIntervention).filter(AIIntervention.id == payload.intervention_id).first()
    if not iv:
        raise HTTPException(status_code=404, detail="Intervention not found.")
    require_room_access(db, iv.room_id, current_user)

    fb = Feedback(
        user_id=current_user.id,
        intervention_id=iv.id,
        helpful=payload.helpful,
        corrected_emotion=payload.corrected_emotion.strip(),
        correction_note=payload.correction_note.strip(),
    )
    db.add(fb)
    db.commit()
    db.refresh(fb)

    # Optional Stage 1B feedback refinement (respects feature flag & consent; never blocks feedback API)
    try:
        from app.ai_harmony.personality.repository import apply_observations_idempotent, get_user_personality_consents
        from app.ai_harmony.personality.types import EvidenceSignal
        from app.core.config import get_settings

        s = get_settings()
        if s.PERSONALITY_ENGINE_ENABLED and s.PERSONALITY_BEHAVIORAL_UPDATES_ENABLED:
            consents = get_user_personality_consents(db, current_user.id)
            if consents.get("personality_behavioral_learning") and payload.correction_note.strip():
                note_low = payload.correction_note.lower()
                fb_signals = []
                if any(w in note_low for w in ("too long", "shorter", "more concise", "briefer")):
                    fb_signals.append(EvidenceSignal(signal_key="conciseness", evidence_value=88.0, confidence=0.85, source="feedback", note="Feedback requested briefer replies"))
                elif any(w in note_low for w in ("too short", "more detail", "elaborate")):
                    fb_signals.append(EvidenceSignal(signal_key="conciseness", evidence_value=14.0, confidence=0.85, source="feedback", note="Feedback requested more detail"))
                if any(w in note_low for w in ("too direct", "too blunt", "gentler", "softer")):
                    fb_signals.append(EvidenceSignal(signal_key="directness", evidence_value=20.0, confidence=0.85, source="feedback", note="Feedback requested gentler tone"))
                elif any(w in note_low for w in ("more direct", "less sugarcoat", "straightforward")):
                    fb_signals.append(EvidenceSignal(signal_key="directness", evidence_value=86.0, confidence=0.85, source="feedback", note="Feedback requested more direct tone"))
                if fb_signals:
                    apply_observations_idempotent(
                        db,
                        user_id=current_user.id,
                        room_id=iv.room_id,
                        conversation_id=iv.conversation_id,
                        source_message_id=iv.trigger_message_id,
                        room_type="feedback",
                        signals=fb_signals,
                        message_weight=1.0,
                        consent_snapshot=True,
                    )
                    db.commit()
    except Exception:
        db.rollback()

    return {
        "id": fb.id,
        "helpful": fb.helpful,
        "corrected_emotion": fb.corrected_emotion,
        "message": "Thank you—your correction helps calibrate how Harmony interprets this conversation.",
    }
