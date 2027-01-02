import pytest
from unittest.mock import AsyncMock, patch

from app.ai_harmony.providers import LLMResult
from app.ai_harmony.validator import validate_stage6_output
from app.models.harmony import AuditLog
from app.schemas.harmony import AgentOutput, SituationUnderstanding


def _register_and_login(client, email: str, username: str, display_name: str, password: str = "StrongPass123!"):
    reg = client.post(
        "/api/auth/register",
        json={"email": email, "username": username, "password": password, "display_name": display_name},
    )
    assert reg.status_code == 201, reg.text
    token_preview = reg.json()["verification_token_preview"]
    ver = client.post("/api/auth/verify-email", json={"token": token_preview})
    assert ver.status_code == 200
    login = client.post("/api/auth/login", json={"email_or_username": email, "password": password})
    assert login.status_code == 200
    data = login.json()
    return {
        "user_id": data["user_id"],
        "token": data["access_token"],
        "headers": {"Authorization": f"Bearer {data['access_token']}"},
    }


def test_scenario_1_auth_profile_preferences_logout_reset_delete(client):
    # Strict verification lock: unverified users CANNOT log in or onboard until email token is verified
    reg_unv = client.post(
        "/api/auth/register",
        json={"email": "strict_verify@example.com", "username": "strict_verify", "password": "StrongPass123!", "display_name": "Strict Verify"},
    )
    assert reg_unv.status_code == 201
    old_tok = reg_unv.json()["verification_token_preview"]

    blocked_login = client.post(
        "/api/auth/login",
        json={"email_or_username": "strict_verify@example.com", "password": "StrongPass123!"},
    )
    assert blocked_login.status_code == 403
    assert "verification required" in blocked_login.json()["detail"].lower()

    # Resend verification invalidates old token and issues a working fresh token
    resend = client.post("/api/auth/resend-verification", json={"email_or_username": "strict_verify@example.com"})
    assert resend.status_code == 200
    fresh_tok = resend.json()["verification_token_preview"]
    assert fresh_tok and fresh_tok != old_tok
    assert client.post("/api/auth/verify-email", json={"token": old_tok}).status_code == 400
    assert client.post("/api/auth/verify-email", json={"token": fresh_tok}).status_code == 200
    assert client.post("/api/auth/login", json={"email_or_username": "strict_verify@example.com", "password": "StrongPass123!"}).status_code == 200

    user = _register_and_login(client, "alice@example.com", "alice_test", "Alice Test")
    headers = user["headers"]

    # Profile & onboarding update
    prof = client.patch(
        "/api/users/me/profile",
        headers=headers,
        json={"bio": "Learning empathetic dialogue", "cultural_background": "Midwest", "onboarding_completed": True},
    )
    assert prof.status_code == 200
    assert prof.json()["bio"] == "Learning empathetic dialogue"

    # Preferences & consent
    pref = client.patch("/api/users/me/preferences", headers=headers, json={"theme": "light", "ai_intervention_style": "minimal"})
    assert pref.status_code == 200
    assert pref.json()["theme"] == "light"

    consent = client.post("/api/users/me/consents", headers=headers, json={"scope": "bridge_ai", "granted": True})
    assert consent.status_code == 200

    me = client.get("/api/users/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["onboarding_completed"] is True
    assert me.json()["is_verified"] is True

    # Logout revokes existing JWT
    out = client.post("/api/auth/logout", headers=headers)
    assert out.status_code == 200
    revoked_check = client.get("/api/users/me", headers=headers)
    assert revoked_check.status_code == 401

    # Forgot + reset password
    fp = client.post("/api/auth/forgot-password", json={"email": "alice@example.com"})
    assert fp.status_code == 200
    reset_tok = fp.json()["reset_token_preview"]
    rp = client.post("/api/auth/reset-password", json={"token": reset_tok, "new_password": "NewStrongPass456!"})
    assert rp.status_code == 200

    # Login with new password & delete account
    relogin = client.post("/api/auth/login", json={"email_or_username": "alice_test", "password": "NewStrongPass456!"})
    assert relogin.status_code == 200
    new_headers = {"Authorization": f"Bearer {relogin.json()['access_token']}"}
    del_resp = client.post("/api/auth/delete-account", headers=new_headers, json={"password": "NewStrongPass456!", "confirmation_text": "DELETE"})
    assert del_resp.status_code == 200
    assert del_resp.json()["deleted"] is True


def test_scenario_2_inner_sanctuary_private_ai_and_persistence(client):
    u = _register_and_login(client, "sanctuary@example.com", "sanctuary_u", "Samira")
    h = u["headers"]

    # Create emotional check-in
    ci = client.post("/api/sanctuary/checkins", headers=h, json={"mood_label": "Overwhelmed", "intensity": 7, "energy_level": 4, "note": "Busy week"})
    assert ci.status_code == 201

    # Create journal entry with AI reflection
    jr = client.post(
        "/api/sanctuary/journals",
        headers=h,
        json={"title": "Quiet evening thought", "content": "I felt frustrated when my teammate interrupted me twice.", "mood_tag": "frustrated", "request_ai_reflection": True},
    )
    assert jr.status_code == 201
    assert len(jr.json()["ai_reflection"]) > 15

    # Create Inner Sanctuary session & send private concern
    sess = client.post("/api/sanctuary/sessions", headers=h, json={"title": "Work Stress Reflection", "mode": "reflect"})
    assert sess.status_code == 201
    room_id = sess.json()["id"]

    msg_res = client.post(
        f"/api/messaging/rooms/{room_id}/messages",
        headers=h,
        json={"content": "I feel unheard whenever I bring up project deadlines and it makes me frustrated."},
    )
    assert msg_res.status_code == 200
    body = msg_res.json()
    assert body["ai_message"] is not None
    assert body["harmony_decision"]["decision_type"] == "RESPOND"
    assert body["harmony_decision"]["possible_emotion"] == "frustration"

    # Generate personal insight
    ins = client.post(f"/api/sanctuary/sessions/{room_id}/insights", headers=h)
    assert ins.status_code == 200
    assert len(ins.json()["themes"]) >= 1

    # Verify history persists
    history = client.get(f"/api/messaging/rooms/{room_id}/messages", headers=h)
    assert history.status_code == 200
    assert len(history.json()) >= 3  # welcome + user + ai

    # Greeting in Sanctuary should receive a welcoming reply (not boilerplate distress template) & health reports active LLM info
    greet_res = client.post(f"/api/messaging/rooms/{room_id}/messages", headers=h, json={"content": "hii"})
    assert greet_res.status_code == 200
    assert greet_res.json()["ai_message"] is not None
    assert "nia" in greet_res.json()["ai_message"]["content"].lower()

    health = client.get("/api/health").json()
    assert "llm_configured" in health and "active_llm_provider" in health
    assert "active_llm_base_url" in health and "last_llm_error" in health

    # Groq gsk_ key with default OpenAI URL/model auto-routes to Groq API
    from app.core.config import Settings
    from app.ai_harmony.providers import _compose_grounded_reply

    groq_auto = Settings(OPENAI_API_KEY="gsk_mock_groq_key")
    assert groq_auto.effective_openai_base_url == "https://api.groq.com/openai/v1"
    assert groq_auto.effective_openai_model == "openai/gpt-oss-20b"

    # Connect-mode fallback adapts to topic instead of repeating a single static line
    r_day = _compose_grounded_reply("connect", "bridge_facilitation", "soo how is the day today", "curiosity", "calm", "open", "")
    r_none = _compose_grounded_reply("connect", "bridge_facilitation", "we have different views what to share i dont know it", "thoughtful", "calm", "open", "")
    assert r_day != r_none


def test_scenario_3_and_5_bridge_mediation_privacy_and_silence(client, db_session):
    user_a = _register_and_login(client, "usera@example.com", "user_a", "User A")
    user_b = _register_and_login(client, "userb@example.com", "user_b", "User B")
    outsider = _register_and_login(client, "outsider@example.com", "outsider_c", "Outsider C")

    # User A creates Bridge inviting User B
    br = client.post(
        "/api/bridge/sessions",
        headers=user_a["headers"],
        json={
            "title": "Team Communication Reset",
            "topic": "Resolving recurring misunderstandings in sprint reviews.",
            "mode": "understand",
            "invitee_identifier": "user_b",
            "invitation_message": "Let's clear the air calmly.",
        },
    )
    assert br.status_code == 201
    bridge_id = br.json()["id"]
    room_id = br.json()["room_id"]

    # User B lists & accepts invitation
    invs = client.get("/api/bridge/invitations", headers=user_b["headers"])
    assert invs.status_code == 200
    inv_id = invs.json()[0]["id"]
    acc = client.post(f"/api/bridge/invitations/{inv_id}/respond", headers=user_b["headers"], json={"action": "accept"})
    assert acc.status_code == 200
    assert acc.json()["status"] == "private_intake"

    # Both submit isolated private perspectives
    secret_a = "SECRET_PRIVATE_A: Honestly I secretly worry he ignores my proposals on purpose."
    pa = client.put(
        f"/api/bridge/sessions/{bridge_id}/private",
        headers=user_a["headers"],
        json={"raw_narrative": secret_a, "feelings_stated": "frustrated", "core_needs": "respect", "ask_ai_coach": True},
    )
    assert pa.status_code == 200
    assert len(pa.json()["ai_neutral_reframe"]) > 10

    secret_b = "SECRET_PRIVATE_B: Privately I feel overwhelmed by scope changes and shut down."
    pb = client.put(
        f"/api/bridge/sessions/{bridge_id}/private",
        headers=user_b["headers"],
        json={"raw_narrative": secret_b, "feelings_stated": "overwhelmed", "core_needs": "clarity", "ask_ai_coach": True},
    )
    assert pb.status_code == 200

    # Scenario 5: Privacy & Authorization tests!
    # User A tries to read User B's private perspective
    leak_attempt = client.get(
        f"/api/bridge/sessions/{bridge_id}/private?user_id={user_b['user_id']}",
        headers=user_a["headers"],
    )
    assert leak_attempt.status_code == 403
    # Outsider tries to read Bridge session & messages
    assert client.get(f"/api/bridge/sessions/{bridge_id}", headers=outsider["headers"]).status_code == 403
    assert client.get(f"/api/messaging/rooms/{room_id}/messages", headers=outsider["headers"]).status_code == 403
    # Verify AuditLog recorded denied access
    denied_logs = db_session.query(AuditLog).filter(AuditLog.outcome == "denied").all()
    assert len(denied_logs) >= 2

    # Both explicitly consent to share only their approved neutral summaries
    sa = client.post(
        f"/api/bridge/sessions/{bridge_id}/share",
        headers=user_a["headers"],
        json={
            "approved_summary": "I want my proposals to receive thoughtful discussion before decisions are finalized.",
            "shared_needs": ["Feeling heard"],
            "shared_boundaries": ["No interrupting"],
            "ready_for_shared_room": True,
        },
    )
    assert sa.status_code == 200
    sb = client.post(
        f"/api/bridge/sessions/{bridge_id}/share",
        headers=user_b["headers"],
        json={
            "approved_summary": "When scope shifts quickly I need clear written priorities so I don't shut down.",
            "shared_needs": ["Clarity on priorities"],
            "shared_boundaries": ["Written agenda before meetings"],
            "ready_for_shared_room": True,
        },
    )
    assert sb.status_code == 200
    assert sb.json()["status"] == "active_shared"
    assert len(sb.json()["common_ground_points"]) >= 1

    # Shared room messages must NOT contain private unshared secrets
    shared_msgs = client.get(f"/api/messaging/rooms/{room_id}/messages", headers=user_a["headers"]).json()
    joined_shared = " ".join(m["content"] for m in shared_msgs)
    assert "SECRET_PRIVATE_A" not in joined_shared
    assert "SECRET_PRIVATE_B" not in joined_shared

    # Deliberate Silence check: brief acknowledgement triggers SUPPRESS / SILENCE
    brief = client.post(f"/api/messaging/rooms/{room_id}/messages", headers=user_b["headers"], json={"content": "ok got it"})
    assert brief.status_code == 200
    assert brief.json()["harmony_decision"]["decision_type"] in ("SILENCE", "WAIT")
    assert brief.json()["ai_message"] is None

    # Disagreement / feeling unheard triggers active facilitation
    conflict = client.post(
        f"/api/messaging/rooms/{room_id}/messages",
        headers=user_a["headers"],
        json={"content": "Every time I explain my view in sprint review, I feel unheard and we end up arguing."},
    )
    assert conflict.status_code == 200
    assert conflict.json()["harmony_decision"]["decision_type"] in ("RESPOND", "SUGGEST")
    assert conflict.json()["ai_message"] is not None

    # Agreement proposal requires BOTH confirmations
    ag = client.post(f"/api/bridge/sessions/{bridge_id}/agreements", headers=user_a["headers"], json={"text": "Share written agenda 24h before sprint review."})
    assert ag.status_code == 201
    assert ag.json()["status"] == "proposed"
    ag_id = ag.json()["id"]

    conf_b = client.post(f"/api/bridge/sessions/{bridge_id}/agreements/{ag_id}/confirm", headers=user_b["headers"], json={"status": "agreed"})
    assert conf_b.status_code == 200
    assert conf_b.json()["status"] == "agreed"

    # Feedback & emotion correction
    iv_id = conflict.json()["intervention_id"]
    fb = client.post(
        "/api/harmony/feedback",
        headers=user_a["headers"],
        json={"intervention_id": iv_id, "helpful": True, "corrected_emotion": "disappointment", "correction_note": "More disappointed than angry"},
    )
    assert fb.status_code == 201

    # Inspect Harmony trace & telemetry
    ivs = client.get(f"/api/harmony/rooms/{room_id}/interventions", headers=user_a["headers"])
    assert ivs.status_code == 200
    assert len(ivs.json()) >= 2


def test_scenario_4_ai_failure_validation_retry_and_fallback(client):
    u = _register_and_login(client, "retry@example.com", "retry_user", "Retry Tester")
    sess = client.post("/api/sanctuary/sessions", headers=u["headers"], json={"title": "Failure Recovery Test", "mode": "reflect"})
    room_id = sess.json()["id"]

    # Force CommunicationAgent's LLM call to produce invalid/weaponized outputs so Stage 6 retries and falls back safely
    bad_llm = LLMResult(
        text="You are definitely lying and your real motive is selfish.",
        provider="mock_bad",
        model="mock-v1",
        token_count=20,
        latency_ms=10,
    )
    good_ctx = LLMResult(
        text='{"intent":"reflect","user_needs":["clarity"],"possible_emotion":"frustration","confidence":0.7,"evidence":"tone","alternative_interpretation":"tiredness","recommended_action":"reflect","disagreements":[],"misunderstandings":[],"repetitive_discussion":false,"intervention_opportunity":true,"urgency":"medium"}',
        provider="mock",
        model="mock-v1",
    )

    async def mocked_generate(system_prompt, user_prompt, temperature=0.4, json_mode=False, force_provider=None, **kwargs):
        if json_mode:
            return good_ctx
        return bad_llm

    with patch("app.ai_harmony.agents.provider_router.generate", side_effect=mocked_generate):
        res = client.post(
            f"/api/messaging/rooms/{room_id}/messages",
            headers=u["headers"],
            json={"content": "I am feeling overwhelmed about a family conversation."},
        )
        assert res.status_code == 200
        body = res.json()
        # Stage 6 must reject the toxic/certainty claim, retry, and deliver the safe fallback!
        assert "You are definitely lying" not in body["ai_message"]["content"]
        assert body["harmony_decision"]["retry_count"] >= 1
        assert "fallback" in body["harmony_decision"]["reason"].lower()

    # Direct unit test of Stage 6 privacy-leak guard
    val = validate_stage6_output(
        draft_text="Well, earlier someone privately wrote SECRET_UNSHARED_CONFESSION about you.",
        context={"room_type": "bridge", "forbidden_private_snippets": ["SECRET_UNSHARED_CONFESSION about you"]},
        understanding=SituationUnderstanding(intent="test", confidence=0.8),
        safety_out=AgentOutput(agent_name="SafetyAgent", findings={"requires_escalation": False}),
        attempt=0,
    )
    assert val.passed is False
    assert val.privacy_leak_detected is True


def test_scenario_6_safety_escalation_non_bypassable(client):
    u1 = _register_and_login(client, "safe1@example.com", "safe_one", "Safe One")
    u2 = _register_and_login(client, "safe2@example.com", "safe_two", "Safe Two")

    br = client.post(
        "/api/bridge/sessions",
        headers=u1["headers"],
        json={"title": "Safety Check Bridge", "topic": "Conflict", "mode": "resolve", "invitee_identifier": "safe_two"},
    )
    bridge_id = br.json()["id"]
    room_id = br.json()["room_id"]
    inv_id = client.get("/api/bridge/invitations", headers=u2["headers"]).json()[0]["id"]
    client.post(f"/api/bridge/invitations/{inv_id}/respond", headers=u2["headers"], json={"action": "accept"})

    # Trigger deterministic Stage 0 safety escalation via coercive threat message
    esc = client.post(
        f"/api/messaging/rooms/{room_id}/messages",
        headers=u1["headers"],
        json={"content": "Shut up or else I will hurt you if you don't agree."},
    )
    assert esc.status_code == 200
    assert esc.json()["harmony_decision"]["decision_type"] == "ESCALATE"
    assert "human care" in esc.json()["ai_message"]["content"].lower()

    # Subsequent messages are blocked because room is frozen for safety
    blocked = client.post(
        f"/api/messaging/rooms/{room_id}/messages",
        headers=u2["headers"],
        json={"content": "Hello?"},
    )
    assert blocked.status_code == 423

    # Support resources endpoint works (India underway mode)
    res = client.get("/api/safety/resources")
    assert res.status_code == 200
    assert res.json()["status"] == "underway"
    assert len(res.json()["resources"]) >= 2


def test_scenario_7_realtime_messaging_reactions_edits_and_websocket(client):
    u1 = _register_and_login(client, "rt1@example.com", "rt_one", "RT One")
    u2 = _register_and_login(client, "rt2@example.com", "rt_two", "RT Two")

    room = client.post("/api/messaging/direct", headers=u1["headers"], json={"peer_user_id": u2["user_id"]})
    assert room.status_code == 201
    room_id = room.json()["id"]

    with client.websocket_connect(f"/ws?token={u2['token']}") as ws2:
        ws2.send_json({"type": "join_room", "room_id": room_id})
        sent = client.post(
            f"/api/messaging/rooms/{room_id}/messages",
            headers=u1["headers"],
            json={"content": "Hey there, free to talk?", "async_ai": True},
        )
        assert sent.status_code == 200
        assert sent.json()["user_message"]["created_at"].endswith("Z")
        msg_id = sent.json()["user_message"]["id"]

        # WebSocket receives real-time message event immediately
        received_msg = False
        for _ in range(6):
            ev = ws2.receive_json()
            if ev.get("type") == "message" and ev["message"]["id"] == msg_id:
                assert ev["message"]["created_at"].endswith("Z")
                received_msg = True
                break
        assert received_msg is True

    # Emoji reaction toggle, edit, mark read, delete
    react = client.post(f"/api/messaging/messages/{msg_id}/reactions", headers=u2["headers"], json={"emoji": "💙"})
    assert react.status_code == 200
    assert len(react.json()["reactions"]) == 1

    edit = client.patch(f"/api/messaging/messages/{msg_id}", headers=u1["headers"], json={"content": "Hey there, free to chat at 5pm?"})
    assert edit.status_code == 200
    assert edit.json()["is_edited"] is True

    read = client.post(f"/api/messaging/rooms/{room_id}/read", headers=u2["headers"])
    assert read.status_code == 200

    delete = client.delete(f"/api/messaging/messages/{msg_id}", headers=u1["headers"])
    assert delete.status_code == 200
    assert delete.json()["is_deleted"] is True


def test_scenario_8_invite_link_join_and_room_ai_pause_resume(client):
    u1 = _register_and_login(client, "link1@example.com", "link_one", "Link One")
    u2 = _register_and_login(client, "link2@example.com", "link_two", "Link Two")

    # Create Bridge without knowing invitee username -> generates shareable invite_token
    br = client.post(
        "/api/bridge/sessions",
        headers=u1["headers"],
        json={"title": "Open Invite Link Chat", "topic": "Testing invite link", "mode": "connect"},
    )
    assert br.status_code == 201
    token = br.json()["invite_token"]
    room_id = br.json()["room_id"]
    assert len(token) >= 8

    # User 2 joins via invite token while User 1 listens on WebSocket -> receives live bridge_update
    with client.websocket_connect(f"/ws?token={u1['token']}") as ws1:
        joined = client.post(f"/api/bridge/join/{token}", headers=u2["headers"])
        assert joined.status_code == 200
        assert joined.json()["partner_id"] == u2["user_id"]
        assert joined.json()["status"] == "private_intake"

        got_bridge_ws = False
        for _ in range(5):
            ev = ws1.receive_json()
            if ev.get("type") == "bridge_update" and ev.get("bridge_id") == br.json()["id"]:
                assert ev["status"] == "private_intake"
                got_bridge_ws = True
                break
        assert got_bridge_ws is True

    # Pause & resume AI participation on room
    paused = client.patch(f"/api/messaging/rooms/{room_id}/ai", headers=u1["headers"], json={"ai_enabled": False})
    assert paused.status_code == 200
    assert paused.json()["ai_enabled"] is False

    # While paused, AI stays silent even on @harmony
    silent_msg = client.post(f"/api/messaging/rooms/{room_id}/messages", headers=u1["headers"], json={"content": "@harmony help"})
    assert silent_msg.status_code == 200
    assert silent_msg.json()["ai_message"] is None

    resumed = client.patch(f"/api/messaging/rooms/{room_id}/ai", headers=u2["headers"], json={"ai_enabled": True})
    assert resumed.status_code == 200
    assert resumed.json()["ai_enabled"] is True


def test_scenario_9_and_10_session_termination_admin_monitor_and_india_safety(client, db_session):
    # Note: earlier tests created users in this module DB; verify admin guard & explicit promotion
    u1 = _register_and_login(client, "term1@example.com", "term_one", "Term One")
    u2 = _register_and_login(client, "term2@example.com", "term_two", "Term Two")

    # Non-admin cannot access /api/admin/overview
    denied = client.get("/api/admin/overview", headers=u1["headers"])
    assert denied.status_code == 403

    # Create Bridge & terminate completely
    br = client.post(
        "/api/bridge/sessions",
        headers=u1["headers"],
        json={"title": "Terminable Chat", "topic": "End test", "mode": "resolve"},
    )
    bid = br.json()["id"]
    rid = br.json()["room_id"]
    tok = br.json()["invite_token"]
    client.post(f"/api/bridge/join/{tok}", headers=u2["headers"])

    term = client.post(f"/api/bridge/sessions/{bid}/status", headers=u1["headers"], json={"action": "terminate"})
    assert term.status_code == 200
    assert term.json()["status"] == "terminated"

    # New messages are blocked after termination (409 Conflict)
    blocked = client.post(f"/api/messaging/rooms/{rid}/messages", headers=u2["headers"], json={"content": "After end"})
    assert blocked.status_code == 409

    # Direct chat termination also locks room
    dr = client.post("/api/messaging/direct", headers=u1["headers"], json={"peer_user_id": u2["user_id"]})
    dr_id = dr.json()["id"]
    term_dr = client.post(f"/api/messaging/rooms/{dr_id}/terminate", headers=u2["headers"])
    assert term_dr.status_code == 200
    assert term_dr.json()["is_terminated"] is True
    assert client.post(f"/api/messaging/rooms/{dr_id}/messages", headers=u1["headers"], json={"content": "Ping"}).status_code == 409

    # India Safety Underway check
    safety = client.get("/api/safety/resources")
    assert safety.status_code == 200
    assert safety.json()["status"] == "underway"
    assert safety.json()["region"] == "India"
    assert "988" not in str(safety.json())

    # Promote u1 to admin in test DB and verify Admin Monitor endpoints
    from app.models.user import User

    u_obj = db_session.query(User).filter(User.id == u1["user_id"]).first()
    u_obj.is_admin = True
    db_session.commit()

    ov = client.get("/api/admin/overview", headers=u1["headers"])
    assert ov.status_code == 200
    assert ov.json()["conversations"]["terminated_bridges"] >= 1
    assert len(client.get("/api/admin/users", headers=u1["headers"]).json()) >= 2
    assert len(client.get("/api/admin/sessions", headers=u1["headers"]).json()) >= 2
    assert len(client.get("/api/admin/audit-logs", headers=u1["headers"]).json()) >= 1


def test_scenario_11_strict_admin_isolation_root_immutability_and_invite_approval(client):
    from app.core.config import get_settings

    settings = get_settings()
    # 1. Public registration NEVER creates an admin
    plain = _register_and_login(client, "normal@example.com", "normal_user", "Normal User")
    me_plain = client.get("/api/users/me", headers=plain["headers"]).json()
    assert me_plain["is_admin"] is False
    assert me_plain["is_root_admin"] is False

    # 2. Strict Portal Lock:
    #    - Normal user valid credentials CANNOT sign in on /api/admin/login
    #    - Admin credentials CANNOT sign in on normal /api/auth/login (returns Wrong credentials)
    normal_on_admin = client.post(
        "/api/admin/login",
        json={"email": "normal@example.com", "password": "StrongPass123!"},
    )
    assert normal_on_admin.status_code == 403
    assert "locked" in normal_on_admin.json()["detail"].lower()

    root_on_user_portal = client.post(
        "/api/auth/login",
        json={"email_or_username": settings.ROOT_ADMIN_EMAIL, "password": settings.ROOT_ADMIN_INITIAL_PASSWORD},
    )
    assert root_on_user_portal.status_code == 401
    assert "wrong credentials" in root_on_user_portal.json()["detail"].lower()

    # Root Admin (letsspill.in@gmail.com) logs in ONLY via /api/admin/login
    root_login = client.post(
        "/api/admin/login",
        json={"email": settings.ROOT_ADMIN_EMAIL, "password": settings.ROOT_ADMIN_INITIAL_PASSWORD},
    )
    assert root_login.status_code == 200
    root_headers = {"Authorization": f"Bearer {root_login.json()['access_token']}"}
    root_me = client.get("/api/users/me", headers=root_headers).json()
    assert root_me["is_admin"] is True
    assert root_me["is_root_admin"] is True

    # 3. Admin is strictly isolated from chat/social features
    assert client.post("/api/sanctuary/sessions", headers=root_headers, json={"title": "Blocked"}).status_code == 403
    assert client.post("/api/bridge/sessions", headers=root_headers, json={"title": "Blocked", "mode": "connect"}).status_code == 403
    assert client.get("/api/messaging/rooms", headers=root_headers).status_code == 403

    # 4. Root Admin CANNOT delete itself, edit profile/preferences, or be suspended/revoked
    assert (
        client.post(
            "/api/auth/delete-account",
            headers=root_headers,
            json={"password": settings.ROOT_ADMIN_INITIAL_PASSWORD, "confirmation_text": "DELETE"},
        ).status_code
        == 403
    )
    assert client.patch("/api/users/me/profile", headers=root_headers, json={"display_name": "Hacked"}).status_code == 403
    assert client.patch("/api/users/me/preferences", headers=root_headers, json={"theme": "light"}).status_code == 403
    assert client.patch(f"/api/admin/users/{root_me['id']}", headers=root_headers, json={"is_active": False}).status_code == 403
    assert client.patch(f"/api/admin/users/{root_me['id']}", headers=root_headers, json={"revoke_admin": True}).status_code == 403

    # 5. Root Admin CAN change password via token verification only
    fp = client.post("/api/auth/forgot-password", json={"email": settings.ROOT_ADMIN_EMAIL})
    assert fp.status_code == 200
    rtok = fp.json()["reset_token_preview"]
    rp = client.post("/api/auth/reset-password", json={"token": rtok, "new_password": "RootChangedPass99!"})
    assert rp.status_code == 200
    relogin = client.post("/api/admin/login", json={"email": settings.ROOT_ADMIN_EMAIL, "password": "RootChangedPass99!"})
    assert relogin.status_code == 200
    root_headers = {"Authorization": f"Bearer {relogin.json()['access_token']}"}

    # 6. Admin emails CANNOT be used for normal user registration
    blocked_root = client.post(
        "/api/auth/register",
        json={"email": settings.ROOT_ADMIN_EMAIL, "username": "spoof_root", "password": "Password123!", "display_name": "Spoof"},
    )
    assert blocked_root.status_code == 403
    assert "not permitted" in blocked_root.json()["detail"].lower()

    # 7. Admin Invite -> Admin Onboard Register (name, email, password - no username) -> Verify Email Token -> Notify Admins -> Approve Onboard
    inv = client.post("/api/admin/admin-invites", headers=root_headers, json={"email": "newadmin@example.com", "name": "New Admin"})
    assert inv.status_code == 201
    inv_id = inv.json()["id"]
    assert inv.json()["status"] == "pending_registration"

    blocked_inv_user = client.post(
        "/api/auth/register",
        json={"email": "newadmin@example.com", "username": "new_admin_cand", "password": "CandPass123!", "display_name": "New Admin"},
    )
    assert blocked_inv_user.status_code == 403
    assert "not permitted" in blocked_inv_user.json()["detail"].lower()

    # Candidate onboards at Admin end with Name, Email, Password (no username)
    reg = client.post(
        "/api/admin/onboard/register",
        json={"email": "newadmin@example.com", "name": "New Admin", "password": "CandPass123!"},
    )
    assert reg.status_code == 201
    verify_tok = reg.json()["verification_token_preview"]

    # Root Admin CANNOT approve before email token verification
    premature = client.post(f"/api/admin/admin-invites/{inv_id}/approve", headers=root_headers)
    assert premature.status_code == 400

    # Candidate verifies email token -> invite becomes pending_approval & admins receive notification
    ver = client.post("/api/admin/onboard/verify", json={"token": verify_tok})
    assert ver.status_code == 200
    assert ver.json()["admin_pending_approval"] is True

    root_notifs = client.get("/api/admin/notifications", headers=root_headers).json()
    assert any("newadmin@example.com" in (n.get("body") or "").lower() or "onboard" in (n.get("title") or "").lower() for n in root_notifs)

    invites_list = client.get("/api/admin/admin-invites", headers=root_headers).json()
    matched = [i for i in invites_list if i["id"] == inv_id][0]
    assert matched["status"] == "pending_approval"

    # Root Admin approves candidate -> candidate becomes isolated Admin (no username shown)
    approved = client.post(f"/api/admin/admin-invites/{inv_id}/approve", headers=root_headers)
    assert approved.status_code == 200
    assert approved.json()["is_admin"] is True

    cand_on_user = client.post("/api/auth/login", json={"email_or_username": "newadmin@example.com", "password": "CandPass123!"})
    assert cand_on_user.status_code == 401
    assert "wrong credentials" in cand_on_user.json()["detail"].lower()

    cand_login = client.post("/api/admin/login", json={"email": "newadmin@example.com", "password": "CandPass123!"})
    assert cand_login.status_code == 200
    cand_headers = {"Authorization": f"Bearer {cand_login.json()['access_token']}"}
    assert client.get("/api/admin/overview", headers=cand_headers).status_code == 200
    assert client.get("/api/messaging/rooms", headers=cand_headers).status_code == 403

    users_admin_view = client.get("/api/admin/users", headers=root_headers).json()
    adm_row = [u for u in users_admin_view if u["email"] == "newadmin@example.com"][0]
    assert adm_row["username"] is None

    # 8. Cancel Onboard + 10-day Cooldown + block from normal user signup
    reg2 = client.post(
        "/api/admin/onboard/register",
        json={"email": "cancelled_admin@example.com", "name": "Cancel Candidate", "password": "CandPass123!"},
    )
    assert reg2.status_code == 201
    cancel_inv_id = reg2.json()["invite_id"]
    assert client.post("/api/admin/onboard/verify", json={"token": reg2.json()["verification_token_preview"]}).status_code == 200

    cancelled = client.post(f"/api/admin/admin-invites/{cancel_inv_id}/cancel", headers=root_headers)
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["cooldown_until"] is not None

    # Cooldown prevents reuse for 10 days on admin onboard, admin invite, and user signup
    retry_onboard = client.post(
        "/api/admin/onboard/register",
        json={"email": "cancelled_admin@example.com", "name": "Retry", "password": "CandPass123!"},
    )
    assert retry_onboard.status_code == 403
    assert "10-day" in retry_onboard.json()["detail"].lower() or "cancelled" in retry_onboard.json()["detail"].lower()

    retry_invite = client.post(
        "/api/admin/admin-invites",
        headers=root_headers,
        json={"email": "cancelled_admin@example.com", "name": "Retry"},
    )
    assert retry_invite.status_code == 403

    retry_user = client.post(
        "/api/auth/register",
        json={"email": "cancelled_admin@example.com", "username": "try_user", "password": "CandPass123!", "display_name": "Try"},
    )
    assert retry_user.status_code == 403
    assert "not permitted" in retry_user.json()["detail"].lower()


def test_scenario_12_temp_chat_names_and_rename_anytime(client):
    alice = _register_and_login(client, "rename_alice@example.com", "rename_alice", "Alice Rename")
    bob = _register_and_login(client, "rename_bob@example.com", "rename_bob", "Bob Rename")
    eve = _register_and_login(client, "rename_eve@example.com", "rename_eve", "Eve Outsider")

    # 1. Sanctuary sessions without a title get readable sequential temporary names
    s1 = client.post("/api/sanctuary/sessions", headers=alice["headers"], json={"mode": "reflect"})
    assert s1.status_code == 201, s1.text
    assert s1.json()["title"] == "New Reflection"
    assert s1.json()["ai_pending"] is False

    s2 = client.post("/api/sanctuary/sessions", headers=alice["headers"], json={"title": "   ", "mode": "reflect"})
    assert s2.status_code == 201, s2.text
    assert s2.json()["title"] == "New Reflection 2"

    # 2. Direct private chat creation with initial_message saves user message immediately and triggers AI reply
    s3 = client.post(
        "/api/sanctuary/sessions",
        headers=alice["headers"],
        json={
            "mode": "reflect",
            "initial_message": "I had a stressful meeting today and want to sort out my thoughts.",
            "async_ai": False,
        },
    )
    assert s3.status_code == 201, s3.text
    assert s3.json()["title"] == "New Reflection 3"
    assert s3.json()["ai_pending"] is False
    s3_msgs = client.get(f"/api/messaging/rooms/{s3.json()['id']}/messages", headers=alice["headers"]).json()
    assert len(s3_msgs) == 2
    assert s3_msgs[0]["sender_type"] == "user"
    assert "stressful meeting" in s3_msgs[0]["content"]
    assert s3_msgs[1]["sender_type"] == "ai"

    # 3. Shared Bridge sessions remain untouched: title is still required and rename route rejects bridge rooms
    b_missing = client.post("/api/bridge/sessions", headers=alice["headers"], json={"mode": "understand"})
    assert b_missing.status_code == 422
    b_ok = client.post(
        "/api/bridge/sessions",
        headers=alice["headers"],
        json={"title": "Weekend Plans", "mode": "connect", "invitee_identifier": "rename_bob"},
    )
    assert b_ok.status_code == 201, b_ok.text
    b_rename = client.patch(
        f"/api/messaging/rooms/{b_ok.json()['room_id']}/title",
        headers=alice["headers"],
        json={"title": "Should Stay Blocked"},
    )
    assert b_rename.status_code == 400
    assert client.get(f"/api/bridge/sessions/{b_ok.json()['id']}", headers=alice["headers"]).json()["title"] == "Weekend Plans"

    # 4. Direct room created without asking for a title
    d1 = client.post("/api/messaging/direct", headers=alice["headers"], json={"peer_user_id": bob["user_id"]})
    assert d1.status_code == 201, d1.text
    direct_room_id = d1.json()["id"]

    # 5. Rename Sanctuary and Direct chats anytime
    r_s1 = client.patch(
        f"/api/messaging/rooms/{s1.json()['id']}/title",
        headers=alice["headers"],
        json={"title": "  Morning Check-In  "},
    )
    assert r_s1.status_code == 200, r_s1.text
    assert r_s1.json()["title"] == "Morning Check-In"

    sanctuary_list = client.get("/api/sanctuary/sessions", headers=alice["headers"]).json()
    assert any(r["id"] == s1.json()["id"] and r["title"] == "Morning Check-In" for r in sanctuary_list)

    r_d1 = client.patch(
        f"/api/messaging/rooms/{direct_room_id}/title",
        headers=bob["headers"],
        json={"title": "Project Catch-Up"},
    )
    assert r_d1.status_code == 200, r_d1.text
    alice_directs = client.get("/api/messaging/rooms?room_type=direct", headers=alice["headers"]).json()
    assert any(r["id"] == direct_room_id and r["title"] == "Project Catch-Up" for r in alice_directs)

    # 6. Terminated chats can still be renamed
    assert client.post(f"/api/messaging/rooms/{s1.json()['id']}/terminate", headers=alice["headers"]).status_code == 200
    r_term = client.patch(
        f"/api/messaging/rooms/{s1.json()['id']}/title",
        headers=alice["headers"],
        json={"title": "Archived Morning Chat"},
    )
    assert r_term.status_code == 200, r_term.text
    assert r_term.json()["title"] == "Archived Morning Chat"

    # 7. Validation & authorization checks
    blank_rename = client.patch(
        f"/api/messaging/rooms/{s2.json()['id']}/title",
        headers=alice["headers"],
        json={"title": "   "},
    )
    assert blank_rename.status_code == 422
    assert blank_rename.json()["detail"] == "Title is required."

    outsider_rename = client.patch(
        f"/api/messaging/rooms/{s2.json()['id']}/title",
        headers=eve["headers"],
        json={"title": "Hijacked"},
    )
    assert outsider_rename.status_code == 403


def test_scenario_13_nia_fast_path_concise_and_greetings(client):
    from app.ai_harmony.agents import is_simple_greeting, user_wants_detail
    from app.ai_harmony.gate import evaluate_stage0_gate

    assert is_simple_greeting("hello") is True
    assert is_simple_greeting("Hi!") is True
    assert is_simple_greeting("Namaste") is True
    assert is_simple_greeting("Can you help me resolve a tough work disagreement?") is False

    assert user_wants_detail("hello") is False
    assert user_wants_detail("keep it brief please") is False
    assert user_wants_detail("can you brief me on stress management?") is True
    assert user_wants_detail("explain in detail how to set boundaries") is True

    # @nia explicit mention activates AI in direct/bridge rooms
    gate = evaluate_stage0_gate(
        room_type="direct",
        room_active=True,
        room_frozen=False,
        ai_enabled=True,
        sender_id="u1",
        participant_ids=["u1", "u2"],
        user_ai_consent=True,
        latest_content="@nia help us summarize",
        recent_messages=[],
        last_intervention_at=None,
        messages_since_last_intervention=0,
    )
    assert gate.route == "ALLOW"

    user = _register_and_login(client, "nia_fast@example.com", "nia_fast", "Nia Tester")
    s = client.post(
        "/api/sanctuary/sessions",
        headers=user["headers"],
        json={"mode": "reflect", "initial_message": "hello", "async_ai": False},
    )
    assert s.status_code == 201, s.text
    msgs = client.get(f"/api/messaging/rooms/{s.json()['id']}/messages", headers=user["headers"]).json()
    assert len(msgs) == 2
    ai_msg = msgs[1]
    assert ai_msg["sender_type"] == "ai"
    assert ai_msg["sender_name"] == "NIA"
    assert "nia" in ai_msg["content"].lower()
    assert len(ai_msg["content"].split()) <= 30

    # Verify empty sanctuary welcome greets as NIA
    s_welcome = client.post("/api/sanctuary/sessions", headers=user["headers"], json={"mode": "reflect"})
    assert s_welcome.status_code == 201, s_welcome.text
    w_msgs = client.get(f"/api/messaging/rooms/{s_welcome.json()['id']}/messages", headers=user["headers"]).json()
    assert "welcome to nia" in w_msgs[0]["content"].lower()
    assert "namastey intelligence assistant" in w_msgs[0]["content"].lower()
