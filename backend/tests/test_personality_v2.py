from __future__ import annotations

import asyncio
import time
import pytest
from sqlalchemy import inspect

from app.ai_harmony import agents as agents_module
from app.ai_harmony import graph as graph_module
from app.ai_harmony.personality import engine as p_engine
from app.ai_harmony.personality.assessment import ASSESSMENT_QUESTIONS, score_assessment
from app.ai_harmony.personality.behavior_analyzer import analyze_message_behavior
from app.ai_harmony.personality.policy import (
    build_adaptive_policy,
    build_single_user_summary,
    merge_situational_state,
)
from app.ai_harmony.personality.repository import (
    apply_observations_idempotent,
    get_or_create_profile,
    override_inferred_dimension,
    reset_inferred_patterns,
)
from app.ai_harmony.personality.scorer import (
    apply_behavioral_signal,
    compute_message_evidence_weight,
    ema_update,
    is_allowed_dimension_key,
)
from app.ai_harmony.personality.types import EvidenceSignal, SituationalSnapshot
from app.ai_harmony.validator import validate_stage6_output
from app.core.config import get_settings
from app.models.harmony import AIIntervention, AuditLog
from app.models.messaging import Message, Room
from app.models.personality import (
    BehaviourObservation,
    ConversationState,
    PersonalityProfile,
    PersonalityScoreHistory,
)
from app.schemas.harmony import AgentOutput, SituationUnderstanding


def _create_verified_user(client, email: str, username: str, password: str = "StrongPass#2026!", display_name: str = "User"):
    reg = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "username": username,
            "password": password,
            "display_name": display_name,
        },
    )
    assert reg.status_code == 201, reg.text
    token_preview = reg.json().get("verification_token_preview")
    assert token_preview, "Expected dev verification token preview"
    ver = client.post("/api/auth/verify-email", json={"token": token_preview})
    assert ver.status_code == 200, ver.text
    login = client.post("/api/auth/login", json={"email_or_username": email, "password": password})
    assert login.status_code == 200, login.text
    access = login.json()["access_token"]
    uid = login.json()["user_id"]
    headers = {"Authorization": f"Bearer {access}"}
    client.patch("/api/users/me/profile", json={"onboarding_completed": True}, headers=headers)
    return uid, headers


@pytest.fixture
def flag_override():
    s = get_settings()
    keys = [
        "PERSONALITY_ENGINE_ENABLED",
        "PERSONALITY_OBSERVATION_ONLY",
        "PERSONALITY_PERSONALIZED_RESPONSES",
        "PERSONALITY_ADAPTIVE_INTERVENTIONS",
        "PERSONALITY_BEHAVIORAL_UPDATES_ENABLED",
        "PERSONALITY_MIN_EVIDENCE_FOR_PERSONALIZATION",
    ]
    orig = {k: getattr(s, k) for k in keys}

    def _set(**kwargs):
        for k, v in kwargs.items():
            setattr(s, k, v)

    yield _set
    for k, v in orig.items():
        setattr(s, k, v)


# ---------------------------------------------------------------------------
# 1. UNIT TESTS
# ---------------------------------------------------------------------------
def test_ema_formula_matches_spec_and_greeting_weight():
    # Exact example from Stage 1B DOCX Section 7: 65 + 0.10 * (90 - 65) = 67.5
    assert ema_update(65.0, 90.0, 0.10) == 67.5
    assert ema_update(98.0, 100.0, 0.5) == 99.0
    assert ema_update(5.0, -20.0, 1.0) == 0.0

    # Greeting-only messages carry ~0 personality evidence weight
    for g in ("hi", "Hello!", "hey", "ok", "thanks", "sure."):
        assert compute_message_evidence_weight(g) == 0.0
    assert compute_message_evidence_weight("I really appreciate detailed step by step examples before deciding.") >= 0.6


def test_assessment_scoring_full_partial_and_reverse_keying():
    # Answer strongly favoring I, N, F, P (INFP preference lean)
    infp_answers = {}
    for q in ASSESSMENT_QUESTIONS:
        dim = q["dimension"]
        d = q["direction"]
        target_high = dim in ("dim_sn", "dim_tf")
        infp_answers[q["id"]] = 5 if (target_high and d == 1) or (not target_high and d == -1) else 1

    res = score_assessment(infp_answers)
    assert res["is_complete"] is True
    assert res["baseline_type_label"] == "INFP"
    assert res["scores"]["dim_ei"] == 0.0
    assert res["scores"]["dim_sn"] == 100.0
    assert res["scores"]["dim_tf"] == 100.0
    assert res["scores"]["dim_jp"] == 0.0
    assert res["confidence"] > 0.7

    # Partial incomplete assessment must NOT assign a definitive 4-letter label
    partial = score_assessment({"ei_1": 5, "sn_2": 1})
    assert partial["is_complete"] is False
    assert partial["baseline_type_label"] == ""
    assert partial["confidence"] < 0.25


def test_behavioral_override_lock_and_sensitive_blocklist():
    assert is_allowed_dimension_key("conciseness") is True
    assert is_allowed_dimension_key("religion") is False
    assert is_allowed_dimension_key("medical_diagnosis") is False
    assert is_allowed_dimension_key("political_affiliation") is False

    # User override locks entry so subsequent automatic updates cannot overwrite it
    entry, old, new, alpha = apply_behavioral_signal(
        {"score": 40.0, "confidence": 0.6, "evidence_count": 3, "locked_by_user": False},
        evidence_value=90.0,
        signal_confidence=1.0,
        base_alpha=0.10,
        message_weight=1.0,
        is_user_override=True,
    )
    assert entry["locked_by_user"] is True
    assert new == 90.0 and alpha == 1.0

    still_locked, _, after_auto, auto_alpha = apply_behavioral_signal(
        entry,
        evidence_value=10.0,
        signal_confidence=0.9,
        base_alpha=0.15,
        message_weight=1.0,
        is_user_override=False,
    )
    assert after_auto == 90.0 and auto_alpha == 0.0
    assert still_locked["locked_by_user"] is True


def test_docx_evolving_conversation_situational_trajectory():
    # Mirrors Stage 1B DOCX Section 4 (3 turns) without reclassifying baseline!
    s1_sigs, s1_ev, _, c1 = analyze_message_behavior("I don't know whether I should leave my job.")
    assert not c1
    assert s1_ev.confusion >= 60 or s1_ev.needs_hint in ("clarification", "observe")
    st1 = merge_situational_state(None, s1_ev)

    s2_sigs, s2_ev, _, _ = analyze_message_behavior("Everyone keeps telling me what to do. I'm tired of it!")
    st2 = merge_situational_state(st1, s2_ev)
    assert st2.frustration > st1.frustration
    assert st2.advice_readiness < st1.advice_readiness

    s3_sigs, s3_ev, _, _ = analyze_message_behavior("Okay, let's compare the advantages and disadvantages step by step.")
    st3 = merge_situational_state(st2, s3_ev)
    assert st3.advice_readiness > st2.advice_readiness
    assert st3.frustration < st2.frustration

    # Correction ("I was just joking") sharply lowers anger/frustration
    _, corr_ev, corr_w, is_corr = analyze_message_behavior("I was just joking, I'm not actually angry!")
    assert is_corr is True and corr_w == 1.0
    st4 = merge_situational_state(st3, corr_ev, is_correction=True)
    assert st4.anger <= 20.0

    # Policy adapts differently for M2 (frustrated) vs M3 (ready for options)
    pol_frust = build_adaptive_policy(
        room_type="sanctuary",
        mode="personalized",
        acting_summary={"has_prefs": False},
        participant_summaries=[],
        situational=st2,
    )
    pol_ready = build_adaptive_policy(
        room_type="sanctuary",
        mode="personalized",
        acting_summary={"has_prefs": False},
        participant_summaries=[],
        situational=st3,
    )
    assert pol_frust.offer_suggestion is False
    assert pol_ready.offer_suggestion is True


def test_multi_user_neutral_bridge_policy_never_leaks_labels():
    sum_a = build_single_user_summary({
        "dim_ei": 15.0, "dim_sn": 80.0, "dim_tf": 85.0, "dim_jp": 20.0,
        "baseline_confidence": 0.85, "baseline_type_label": "INFP",
        "declared_prefs": {"tone": "warm_empathetic"},
    })
    sum_b = build_single_user_summary({
        "dim_ei": 85.0, "dim_sn": 20.0, "dim_tf": 20.0, "dim_jp": 85.0,
        "baseline_confidence": 0.85, "baseline_type_label": "ESTJ",
        "declared_prefs": {"tone": "direct_analytical", "structure": "structured"},
    })
    assert "baseline_type_label" not in sum_a
    assert "baseline_type_label" not in sum_b

    pol = build_adaptive_policy(
        room_type="bridge",
        mode="adaptive",
        acting_summary=sum_a,
        participant_summaries=[sum_a, sum_b],
        situational=SituationalSnapshot(frustration=50.0, advice_readiness=60.0),
    )
    prompt_block = pol.to_prompt_block()
    assert pol.mediation_strategy == "acknowledge_feelings_briefly_then_offer_practical_next_step"
    assert "INFP" not in prompt_block
    assert "ESTJ" not in prompt_block


# ---------------------------------------------------------------------------
# 2. INTEGRATION, MULTI-USER, PRIVACY, FAILURE & CONCURRENCY TESTS
# ---------------------------------------------------------------------------
def test_personality_api_lifecycle_isolation_and_admin_firewall(client, db_session, flag_override):
    flag_override(
        PERSONALITY_ENGINE_ENABLED=True,
        PERSONALITY_OBSERVATION_ONLY=False,
        PERSONALITY_PERSONALIZED_RESPONSES=True,
        PERSONALITY_ADAPTIVE_INTERVENTIONS=True,
        PERSONALITY_BEHAVIORAL_UPDATES_ENABLED=True,
    )

    uid_a, hdr_a = _create_verified_user(client, "pers_a@example.com", "pers_a", display_name="Maya P")
    uid_b, hdr_b = _create_verified_user(client, "pers_b@example.com", "pers_b", display_name="Arjun P")

    # Questions endpoint works
    qs = client.get("/api/personality/assessment/questions", headers=hdr_a)
    assert qs.status_code == 200
    assert qs.json()["total_questions"] == 16

    # Submit assessment for User A (INFP-leaning)
    ans_a = {q["id"]: (5 if (q["dimension"] in ("dim_sn", "dim_tf")) == (q["direction"] == 1) else 1) for q in ASSESSMENT_QUESTIONS}
    sub_a = client.post("/api/personality/assessment/submit", json={"answers": ans_a, "apply_suggested_prefs": True}, headers=hdr_a)
    assert sub_a.status_code == 200
    assert sub_a.json()["scoring"]["baseline_type_label"] == "INFP"

    # Explicit preference update & override
    pref_res = client.patch(
        "/api/personality/preferences",
        json={"depth": "concise", "personal_values": ["honesty", "autonomy"]},
        headers=hdr_a,
    )
    assert pref_res.status_code == 200
    assert pref_res.json()["declared_preferences"]["depth"] == "concise"
    assert "honesty" in pref_res.json()["personal_values"]

    ov_res = client.post(
        "/api/personality/inferred/override",
        json={"dimension_key": "directness", "new_score": 25.0, "reason": "Prefer gentle tone"},
        headers=hdr_a,
    )
    assert ov_res.status_code == 200
    dir_item = next(x for x in ov_res.json()["inferred_behavioral_patterns"] if x["key"] == "directness")
    assert dir_item["locked_by_user"] is True and dir_item["score"] == 25.0

    # Cross-user profile exfiltration attempt MUST return 403 + AuditLog
    exfil = client.get(f"/api/personality/profile?user_id={uid_a}", headers=hdr_b)
    assert exfil.status_code == 403
    audit = db_session.query(AuditLog).filter(
        AuditLog.action == "personality_profile_exfiltration_attempt",
        AuditLog.actor_user_id == uid_b,
    ).first()
    assert audit is not None

    # Grant consents for User A only
    assert client.post("/api/users/me/consents", json={"scope": "personality_personalization", "granted": True}, headers=hdr_a).status_code == 200
    assert client.post("/api/users/me/consents", json={"scope": "personality_behavioral_learning", "granted": True}, headers=hdr_a).status_code == 200

    # User A chats in Sanctuary -> observation logged + V2 trace recorded
    s_room = client.post("/api/sanctuary/sessions", json={"title": "V2 Test", "mode": "reflect"}, headers=hdr_a).json()
    m1 = client.post(
        f"/api/messaging/rooms/{s_room['id']}/messages",
        json={"content": "Please be brief and give me bullet points with practical examples.", "async_ai": False},
        headers=hdr_a,
    )
    assert m1.status_code == 200
    ai_meta = m1.json()["ai_message"]["metadata_json"]
    assert ai_meta["personality_mode"] == "adaptive"
    assert ai_meta["personality_note"]

    # Intervention trace contains personality metadata, but llm_understanding_snapshot is stripped from API response
    ivs = client.get(f"/api/harmony/rooms/{s_room['id']}/interventions", headers=hdr_a).json()
    assert ivs[0]["trace_json"]["personality"]["mode"] == "adaptive"
    assert "llm_understanding_snapshot" not in ivs[0]["trace_json"]["personality"]

    # Feedback hook records correction observation
    iv_id = m1.json()["intervention_id"]
    fb = client.post(
        "/api/harmony/feedback",
        json={"intervention_id": iv_id, "helpful": False, "correction_note": "Too long, please be more concise"},
        headers=hdr_a,
    )
    assert fb.status_code == 201

    obs_a = client.get("/api/personality/observations", headers=hdr_a).json()
    assert len(obs_a) >= 2

    # User B did NOT consent -> NO observations recorded even after sending a detailed message
    s_room_b = client.post("/api/sanctuary/sessions", json={"title": "No Consent", "mode": "reflect"}, headers=hdr_b).json()
    client.post(
        f"/api/messaging/rooms/{s_room_b['id']}/messages",
        json={"content": "Please give me step by step bullet points with examples.", "async_ai": False},
        headers=hdr_b,
    )
    obs_b = client.get("/api/personality/observations", headers=hdr_b).json()
    assert len(obs_b) == 0

    # Greeting message in Sanctuary does NOT add new observations for User A
    before_cnt = len(obs_a)
    client.post(
        f"/api/messaging/rooms/{s_room['id']}/messages",
        json={"content": "hello", "async_ai": False},
        headers=hdr_a,
    )
    assert len(client.get("/api/personality/observations", headers=hdr_a).json()) == before_cnt

    # Duplicate/idempotent observation guard directly verified
    sample_msg = db_session.query(Message).filter(Message.room_id == s_room["id"], Message.sender_type == "user").first()
    dup_added = apply_observations_idempotent(
        db_session,
        user_id=uid_a,
        room_id=s_room["id"],
        conversation_id=s_room["conversation_id"],
        source_message_id=sample_msg.id,
        room_type="sanctuary",
        signals=[EvidenceSignal(signal_key="conciseness", evidence_value=92.0, confidence=0.9, note="dup test")],
        message_weight=0.9,
        consent_snapshot=True,
    )
    assert dup_added == 0

    # Reset inferred clears observations & inferred patterns, preserves baseline assessment
    rst = client.post("/api/personality/inferred/reset?include_baseline=false", headers=hdr_a)
    assert rst.status_code == 200
    assert rst.json()["profile"]["baseline"]["type_label"] == "INFP"
    assert len(client.get("/api/personality/observations", headers=hdr_a).json()) == 0

    # Admin firewall: Root admin cannot access user personality endpoints
    s = get_settings()
    adm_login = client.post("/api/admin/login", json={"email": s.ROOT_ADMIN_EMAIL, "password": s.ROOT_ADMIN_INITIAL_PASSWORD})
    assert adm_login.status_code == 200
    adm_hdr = {"Authorization": f"Bearer {adm_login.json()['access_token']}"}
    assert client.get("/api/personality/profile", headers=adm_hdr).status_code == 403


def test_observation_only_mode_and_disabled_mode(client, flag_override):
    uid, hdr = _create_verified_user(client, "obs_mode@example.com", "obs_mode", display_name="Obs User")
    client.post("/api/users/me/consents", json={"scope": "personality_personalization", "granted": True}, headers=hdr)
    client.post("/api/users/me/consents", json={"scope": "personality_behavioral_learning", "granted": True}, headers=hdr)
    room = client.post("/api/sanctuary/sessions", json={"title": "Modes", "mode": "reflect"}, headers=hdr).json()

    # Observation-only: logs observations, does NOT apply style directives to prompt
    flag_override(
        PERSONALITY_ENGINE_ENABLED=True,
        PERSONALITY_OBSERVATION_ONLY=True,
        PERSONALITY_PERSONALIZED_RESPONSES=True,
        PERSONALITY_BEHAVIORAL_UPDATES_ENABLED=True,
    )
    r_obs = client.post(
        f"/api/messaging/rooms/{room['id']}/messages",
        json={"content": "Please be very concise and give me clear bullet points.", "async_ai": False},
        headers=hdr,
    )
    assert r_obs.status_code == 200
    assert r_obs.json()["ai_message"]["metadata_json"]["personality_mode"] == "observation_only"
    ivs = client.get(f"/api/harmony/rooms/{room['id']}/interventions", headers=hdr).json()
    assert ivs[0]["trace_json"]["personality"]["applied_to_prompt"] is False

    # Disabled: zero personality trace, V1 behavior identical
    flag_override(PERSONALITY_ENGINE_ENABLED=False)
    r_off = client.post(
        f"/api/messaging/rooms/{room['id']}/messages",
        json={"content": "Sharing another reflection today for comparison.", "async_ai": False},
        headers=hdr,
    )
    assert r_off.status_code == 200
    assert r_off.json()["ai_message"]["metadata_json"]["personality_mode"] == "disabled"


def test_stage6_personality_leak_guard_and_failure_fallback(db_session, flag_override, monkeypatch):
    # Stage 6 MUST block leaking private 4-letter type label or assessment phrase in Bridge room
    val_label = validate_stage6_output(
        draft_text="Since you are an INFP, I think you feel deeply hurt here.",
        context={"room_type": "bridge", "forbidden_personality_tokens": ["INFP"]},
        understanding=SituationUnderstanding(intent="reflect", confidence=0.8),
        safety_out=AgentOutput(agent_name="SafetyAgent", findings={}),
        attempt=0,
    )
    assert val_label.passed is False
    assert val_label.privacy_leak_detected is True

    val_phrase = validate_stage6_output(
        draft_text="Based on your personality assessment, you avoid confrontation.",
        context={"room_type": "bridge", "forbidden_personality_tokens": []},
        understanding=SituationUnderstanding(intent="reflect", confidence=0.8),
        safety_out=AgentOutput(agent_name="SafetyAgent", findings={}),
        attempt=0,
    )
    assert val_phrase.passed is False
    assert val_phrase.privacy_leak_detected is True

    # Stage 1B failure fallback: raising inside get_profile falls back gracefully to disabled
    flag_override(PERSONALITY_ENGINE_ENABLED=True, PERSONALITY_OBSERVATION_ONLY=False, PERSONALITY_PERSONALIZED_RESPONSES=True)

    def _boom(*args, **kwargs):
        raise RuntimeError("simulated personality DB error")

    monkeypatch.setattr(
        p_engine,
        "get_user_personality_consents",
        lambda *a, **k: {"personality_personalization": True, "personality_behavioral_learning": True},
    )
    monkeypatch.setattr(p_engine, "get_profile", _boom)
    bundle = p_engine.run_stage1b_realtime(
        db_session,
        room_type="sanctuary",
        conversation_id="fake-conv",
        acting_user_id="fake-user",
        participant_ids=["fake-user"],
        latest_message="Hello there, testing fallback",
    )
    assert bundle.enabled is False
    assert bundle.policy.fallback_used is True


def test_performance_zero_extra_llm_calls_and_overhead(client, flag_override, monkeypatch):
    from app.ai_harmony import providers as prov_module

    _, hdr = _create_verified_user(client, "perf_v2@example.com", "perf_v2", display_name="Perf User")
    client.post("/api/users/me/consents", json={"scope": "personality_personalization", "granted": True}, headers=hdr)
    client.post("/api/users/me/consents", json={"scope": "personality_behavioral_learning", "granted": True}, headers=hdr)
    room = client.post("/api/sanctuary/sessions", json={"title": "Perf", "mode": "reflect"}, headers=hdr).json()

    calls = {"n": 0}
    orig_gen = prov_module.provider_router.generate

    async def _counting_gen(*args, **kwargs):
        calls["n"] += 1
        return await orig_gen(*args, **kwargs)

    monkeypatch.setattr(prov_module.provider_router, "generate", _counting_gen)

    # V1 baseline
    flag_override(PERSONALITY_ENGINE_ENABLED=False)
    calls["n"] = 0
    t0 = time.monotonic()
    r1 = client.post(
        f"/api/messaging/rooms/{room['id']}/messages",
        json={"content": "I feel uncertain about whether to switch roles and want to think clearly.", "async_ai": False},
        headers=hdr,
    )
    v1_ms = int((time.monotonic() - t0) * 1000)
    v1_calls = calls["n"]
    assert r1.status_code == 200

    # V2 adaptive
    flag_override(
        PERSONALITY_ENGINE_ENABLED=True,
        PERSONALITY_OBSERVATION_ONLY=False,
        PERSONALITY_PERSONALIZED_RESPONSES=True,
        PERSONALITY_ADAPTIVE_INTERVENTIONS=True,
        PERSONALITY_BEHAVIORAL_UPDATES_ENABLED=True,
    )
    calls["n"] = 0
    t1 = time.monotonic()
    r2 = client.post(
        f"/api/messaging/rooms/{room['id']}/messages",
        json={"content": "Please compare the pros and cons step by step in a structured list.", "async_ai": False},
        headers=hdr,
    )
    v2_ms = int((time.monotonic() - t1) * 1000)
    v2_calls = calls["n"]
    assert r2.status_code == 200

    # CRITICAL GUARANTEE: zero extra LLM calls on synchronous real-time path!
    assert v2_calls == v1_calls, f"Expected equal LLM calls, got V1={v1_calls}, V2={v2_calls}"
    print(f"\n[BENCHMARK] V1: {v1_ms}ms ({v1_calls} LLM calls) | V2 Adaptive: {v2_ms}ms ({v2_calls} LLM calls)")
