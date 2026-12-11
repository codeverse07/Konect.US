from __future__ import annotations

from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from app.models.bridge import AgreementPoint, BridgeSession, PrivatePerspective, SharedApprovedInfo
from app.models.messaging import Conversation, Message, Room, RoomParticipant
from app.models.user import Profile, UserPreference


def collect_stage1_context(
    db: Session,
    *,
    room: Room,
    conversation: Conversation,
    acting_user_id: str,
    private_perspective_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Stage 1 — Context Collection with STRICT privacy separation.
    - For 'sanctuary': retrieves only the owner's own conversation history & preferences.
    - For 'bridge' shared room: NEVER queries PrivatePerspective! Only reads SharedApprovedInfo,
      shared Conversation messages, shared AgreementPoints, and participant style preferences.
    - For 'bridge_private': reads ONLY acting_user_id's own PrivatePerspective.
    """
    participants = (
        db.query(RoomParticipant)
        .filter(RoomParticipant.room_id == room.id, RoomParticipant.left_at.is_(None))
        .all()
    )
    participant_profiles: List[Dict[str, Any]] = []
    for p in participants:
        prof = db.query(Profile).filter(Profile.user_id == p.user_id).first()
        pref = db.query(UserPreference).filter(UserPreference.user_id == p.user_id).first()
        participant_profiles.append(
            {
                "user_id": p.user_id,
                "display_name": prof.display_name if prof else "Participant",
                "communication_style": prof.communication_style if prof else "reflective",
                "preferred_language": prof.preferred_language if prof else "en",
                "ai_intervention_style": pref.ai_intervention_style if pref else "balanced",
                "ai_consent": p.ai_consent,
            }
        )

    # Bounded conversation history (last 14 messages in this specific conversation)
    recent_msgs = (
        db.query(Message)
        .filter(Message.conversation_id == conversation.id, Message.is_deleted.is_(False))
        .order_by(Message.created_at.desc())
        .limit(14)
        .all()
    )
    recent_msgs.reverse()

    history_payload = [
        {
            "id": m.id,
            "sender_user_id": m.sender_user_id,
            "sender_type": m.sender_type,
            "content": m.content,
            "created_at": m.created_at.isoformat(),
        }
        for m in recent_msgs
    ]

    context: Dict[str, Any] = {
        "room_id": room.id,
        "room_type": room.room_type,
        "conversation_id": conversation.id,
        "mode": conversation.mode,
        "acting_user_id": acting_user_id,
        "participants": participant_profiles,
        "recent_messages": history_payload,
        "shared_approved_info": [],
        "unresolved_points": [],
        "agreed_points": [],
        "forbidden_private_snippets": [],  # Used ONLY internally by Stage 6 leak-detector, NEVER passed to shared prompts!
    }

    if room.room_type == "bridge":
        bridge = db.query(BridgeSession).filter(BridgeSession.room_id == room.id).first()
        if bridge:
            context["bridge_session_id"] = bridge.id
            context["bridge_title"] = bridge.title
            context["bridge_topic"] = bridge.topic
            context["bridge_status"] = bridge.status
            context["mode"] = bridge.mode

            if private_perspective_id:
                # Private coaching context: ONLY this user's perspective, NEVER partner's
                persp = (
                    db.query(PrivatePerspective)
                    .filter(
                        PrivatePerspective.id == private_perspective_id,
                        PrivatePerspective.user_id == acting_user_id,
                    )
                    .first()
                )
                if persp:
                    context["own_private_perspective"] = {
                        "raw_narrative": persp.raw_narrative,
                        "feelings_stated": persp.feelings_stated,
                        "core_needs": persp.core_needs,
                    }
            else:
                # Shared room context: ONLY explicitly consented SharedApprovedInfo
                shared = (
                    db.query(SharedApprovedInfo)
                    .filter(
                        SharedApprovedInfo.bridge_session_id == bridge.id,
                        SharedApprovedInfo.revoked_at.is_(None),
                    )
                    .all()
                )
                context["shared_approved_info"] = [
                    {
                        "owner_user_id": item.owner_user_id,
                        "approved_summary": item.approved_summary,
                        "shared_needs": item.shared_needs,
                        "shared_boundaries": item.shared_boundaries,
                    }
                    for item in shared
                ]
                agreements = (
                    db.query(AgreementPoint)
                    .filter(AgreementPoint.bridge_session_id == bridge.id)
                    .all()
                )
                context["agreed_points"] = [a.text for a in agreements if a.status == "agreed"]
                context["unresolved_points"] = [a.text for a in agreements if a.status != "agreed"]

                # Collect raw private sentences ONLY into validator-side leak guard (never sent to LLM prompt)
                privs = (
                    db.query(PrivatePerspective)
                    .filter(PrivatePerspective.bridge_session_id == bridge.id)
                    .all()
                )
                snippets: List[str] = []
                approved_texts = " ".join(s["approved_summary"].lower() for s in context["shared_approved_info"])
                for pv in privs:
                    for sent in pv.raw_narrative.split("."):
                        s_clean = sent.strip()
                        if len(s_clean) >= 18 and s_clean.lower() not in approved_texts:
                            snippets.append(s_clean)
                context["forbidden_private_snippets"] = snippets

    return context
