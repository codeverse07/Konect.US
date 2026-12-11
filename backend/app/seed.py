from datetime import datetime, timezone
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import (
    AgreementPoint,
    BridgeSession,
    ConsentRecord,
    Conversation,
    EmotionalCheckIn,
    Invitation,
    JournalEntry,
    Message,
    Notification,
    PrivatePerspective,
    Profile,
    Room,
    RoomParticipant,
    SharedApprovedInfo,
    User,
    UserPreference,
)


def seed_demo_data(db: Session) -> None:
    if db.query(User).first() is not None:
        return

    maya = User(
        email="maya@konect.us",
        username="maya",
        password_hash=hash_password("MayaDemo123!"),
        is_verified=True,
        onboarding_completed=True,
    )
    arjun = User(
        email="arjun@konect.us",
        username="arjun",
        password_hash=hash_password("ArjunDemo123!"),
        is_verified=True,
        onboarding_completed=True,
    )
    elena = User(
        email="elena@konect.us",
        username="elena",
        password_hash=hash_password("ElenaDemo123!"),
        is_verified=True,
        onboarding_completed=True,
    )
    db.add_all([maya, arjun, elena])
    db.flush()

    db.add_all([
        Profile(
            user_id=maya.id,
            display_name="Maya Lin",
            bio="Product designer exploring mindful family & cross-cultural communication.",
            avatar_color="#6366f1",
            cultural_background="East Asian / Pacific Northwest",
            communication_style="empathetic",
            pronouns="she/her",
        ),
        Profile(
            user_id=arjun.id,
            display_name="Arjun Mehta",
            bio="Software engineer working on balanced dialogue under deadline pressure.",
            avatar_color="#0ea5e9",
            cultural_background="South Asian / Bengaluru & Austin",
            communication_style="analytical",
            pronouns="he/him",
        ),
        Profile(
            user_id=elena.id,
            display_name="Elena Rossi",
            bio="Community organizer interested in restorative conversations.",
            avatar_color="#ec4899",
            cultural_background="Mediterranean / New York",
            communication_style="direct",
            pronouns="she/her",
        ),
    ])

    for u in (maya, arjun, elena):
        db.add(UserPreference(user_id=u.id, theme="dark"))
        for scope in ("sanctuary_memory", "bridge_ai", "shared_insights"):
            db.add(ConsentRecord(user_id=u.id, scope=scope, granted=True))

    # Maya's Inner Sanctuary
    s_room = Room(room_type="sanctuary", title="Balancing Work & Family Expectations", owner_user_id=maya.id, ai_enabled=True)
    db.add(s_room)
    db.flush()
    db.add(RoomParticipant(room_id=s_room.id, user_id=maya.id, role="owner"))
    s_conv = Conversation(room_id=s_room.id, owner_user_id=maya.id, kind="sanctuary", title=s_room.title, mode="reflect")
    db.add(s_conv)
    db.flush()
    db.add_all([
        Message(
            conversation_id=s_conv.id,
            room_id=s_room.id,
            sender_type="ai",
            content="Welcome back to your Inner Sanctuary, Maya. Take a breath—what has been weighing on your mind lately?",
            metadata_json={"decision_type": "RESPOND", "possible_emotion": "welcoming", "confidence": 1.0},
        ),
        Message(
            conversation_id=s_conv.id,
            room_id=s_room.id,
            sender_user_id=maya.id,
            sender_type="user",
            content="Whenever Arjun and I discuss holiday plans, I feel like my family traditions get brushed aside for logistics.",
        ),
        Message(
            conversation_id=s_conv.id,
            room_id=s_room.id,
            sender_type="ai",
            content=(
                "It sounds like you might be feeling hurt or unheard around something deeply meaningful to your heritage. "
                "Am I understanding that correctly? If you'd like, we can clarify what you wish Arjun understood before "
                "you bring it into a shared Bridge."
            ),
            metadata_json={
                "decision_type": "RESPOND",
                "possible_emotion": "hurt or unheard",
                "confidence": 0.76,
                "evidence": "mention of family traditions feeling brushed aside",
                "alternative_interpretation": "fatigue from recurring planning stress",
            },
        ),
    ])

    db.add(
        EmotionalCheckIn(
            user_id=maya.id,
            mood_label="Reflective",
            intensity=6,
            energy_level=5,
            note="Wanting to approach our Bridge talk calmly without getting defensive.",
            tags=["family", "calm-prep"],
        )
    )
    db.add(
        JournalEntry(
            user_id=maya.id,
            title="Preparing for our Bridge conversation",
            prompt_used="What part of a recent disagreement is fact, and what part is an assumption?",
            content="Fact: we only have 5 days of PTO. Assumption: Arjun doesn't value my parents' traditions. Maybe he is just stressed about travel.",
            mood_tag="hopeful",
            ai_reflection="That distinction between limited PTO and assumed intent is a powerful anchor. Holding space for both realities can open a much softer conversation.",
        )
    )

    # Active Bridge between Maya & Arjun
    b_room = Room(room_type="bridge", title="Holiday Planning & Family Traditions", owner_user_id=maya.id, ai_enabled=True)
    db.add(b_room)
    db.flush()
    db.add_all([
        RoomParticipant(room_id=b_room.id, user_id=maya.id, role="owner", ai_consent=True),
        RoomParticipant(room_id=b_room.id, user_id=arjun.id, role="participant", ai_consent=True),
    ])
    b_conv = Conversation(room_id=b_room.id, kind="bridge_shared", title=b_room.title, mode="understand")
    db.add(b_conv)
    db.flush()

    bridge = BridgeSession(
        room_id=b_room.id,
        conversation_id=b_conv.id,
        creator_id=maya.id,
        partner_id=arjun.id,
        title="Holiday Planning & Family Traditions",
        topic="Finding a holiday schedule that honors both families without burnout.",
        mode="understand",
        status="active_shared",
        creator_ready=True,
        partner_ready=True,
        common_ground_summary="Both Maya and Arjun care deeply about family connection and want a restful, respectful holiday.",
        common_ground_points=[
            "Both value spending meaningful time with family.",
            "Both want to avoid exhausting back-to-back travel.",
        ],
    )
    db.add(bridge)
    db.flush()

    db.add(
        Invitation(
            bridge_session_id=bridge.id,
            inviter_id=maya.id,
            invitee_id=arjun.id,
            invitee_email=arjun.email,
            message="Let's talk through holiday plans calmly using The Bridge.",
            invite_token="demo-seed-token-maya-arjun",
            status="accepted",
            responded_at=datetime.now(timezone.utc),
        )
    )
    db.add_all([
        PrivatePerspective(
            bridge_session_id=bridge.id,
            user_id=maya.id,
            raw_narrative="I stayed quiet last time because I felt rushed, and privately I worried his spreadsheet approach leaves no room for emotion.",
            feelings_stated="Anxious about feeling dismissed",
            core_needs="Emotional acknowledgement of family rituals",
            ai_identified_concerns=["feeling rushed during logistics", "desire for cultural traditions to be honored"],
            ai_neutral_reframe="I want to make sure our holiday plans leave genuine space for my family's traditions, not just travel logistics.",
            ai_confidence=0.81,
        ),
        PrivatePerspective(
            bridge_session_id=bridge.id,
            user_id=arjun.id,
            raw_narrative="Privately, I'm exhausted from work and afraid two flights in five days will leave us arguing from sheer fatigue.",
            feelings_stated="Overwhelmed by travel burnout",
            core_needs="Rest and realistic pacing",
            ai_identified_concerns=["burnout from tight travel", "wanting peaceful time together"],
            ai_neutral_reframe="I care about seeing both families, and I'm trying to protect our energy so we can actually enjoy the time together.",
            ai_confidence=0.79,
        ),
    ])
    db.add_all([
        SharedApprovedInfo(
            bridge_session_id=bridge.id,
            owner_user_id=maya.id,
            approved_summary="I want to make sure our holiday plans leave genuine space for my family's traditions, not just travel logistics.",
            shared_needs=["Honoring family traditions", "Feeling heard before deciding"],
            shared_boundaries=["Avoid last-minute schedule changes"],
        ),
        SharedApprovedInfo(
            bridge_session_id=bridge.id,
            owner_user_id=arjun.id,
            approved_summary="I care about seeing both families, and I'm trying to protect our energy so we can actually enjoy the time together.",
            shared_needs=["Realistic travel pacing", "At least one quiet rest day"],
            shared_boundaries=["Maximum one flight leg per trip"],
        ),
    ])
    db.add(
        AgreementPoint(
            bridge_session_id=bridge.id,
            proposed_by_user_id=maya.id,
            text="Alternate primary holiday hosting each year while keeping a video ritual for the other family.",
            status="proposed",
            creator_confirmed=True,
            partner_confirmed=False,
        )
    )
    db.add_all([
        Message(
            conversation_id=b_conv.id,
            room_id=b_room.id,
            sender_type="ai",
            content=(
                "Welcome to the shared Bridge space for \"Holiday Planning & Family Traditions\" (Understand mode).\n\n"
                "From what you each consented to share, you both value meaningful family time and want to avoid holiday burnout. "
                "Would you like to start by sharing what one ritual matters most to each of you?"
            ),
            metadata_json={"decision_type": "RESPOND", "possible_emotion": "collaborative readiness", "confidence": 0.85},
        ),
        Message(
            conversation_id=b_conv.id,
            room_id=b_room.id,
            sender_user_id=maya.id,
            sender_type="user",
            content="For me, having dinner together on the first evening with my parents really matters.",
        ),
    ])

    # Pending Bridge invitation for Maya from Elena to test Invitation Accept/Decline right away
    b2_room = Room(room_type="bridge", title="Community Workshop Formats", owner_user_id=elena.id, ai_enabled=True)
    db.add(b2_room)
    db.flush()
    db.add(RoomParticipant(room_id=b2_room.id, user_id=elena.id, role="owner", ai_consent=True))
    b2_conv = Conversation(room_id=b2_room.id, kind="bridge_shared", title=b2_room.title, mode="connect")
    db.add(b2_conv)
    db.flush()
    b2 = BridgeSession(
        room_id=b2_room.id,
        conversation_id=b2_conv.id,
        creator_id=elena.id,
        partner_id=maya.id,
        title="Community Workshop Formats",
        topic="Exploring inclusive discussion circles for neighborhood members.",
        mode="connect",
        status="invited",
    )
    db.add(b2)
    db.flush()
    db.add(PrivatePerspective(bridge_session_id=b2.id, user_id=elena.id))
    db.add(
        Invitation(
            bridge_session_id=b2.id,
            inviter_id=elena.id,
            invitee_id=maya.id,
            invitee_email=maya.email,
            message="Would love to brainstorm workshop ideas with you in Connect mode!",
            invite_token="demo-seed-token-elena-maya",
            status="pending",
        )
    )
    db.add(
        Notification(
            user_id=maya.id,
            kind="invitation",
            title="Bridge Invitation from Elena Rossi",
            body="You've been invited to \"Community Workshop Formats\" (connect mode).",
            link_url=f"/bridge?session={b2.id}",
        )
    )

    db.commit()
