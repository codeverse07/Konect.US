from __future__ import annotations

import pytest

from app.ai_harmony import providers as prov_module
from app.ai_harmony.personality.assessment import ASSESSMENT_QUESTIONS
from app.ai_harmony.personality.behavior_analyzer import analyze_message_behavior
from app.ai_harmony.personality.types import AdaptiveResponsePolicy
from app.ai_harmony.providers import LocalStructuredProvider
from app.core.config import get_settings


def _setup_user(client, email: str, username: str, display_name: str):
    reg = client.post(
        "/api/auth/register",
        json={"email": email, "username": username, "password": "StrongPass#2026!", "display_name": display_name},
    )
    assert reg.status_code == 201, reg.text
    ver = client.post("/api/auth/verify-email", json={"token": reg.json()["verification_token_preview"]})
    assert ver.status_code == 200, ver.text
    login = client.post("/api/auth/login", json={"email_or_username": email, "password": "StrongPass#2026!"})
    assert login.status_code == 200, login.text
    hdr = {"Authorization": f"Bearer {login.json()['access_token']}"}
    client.patch("/api/users/me/profile", json={"onboarding_completed": True}, headers=hdr)
    return login.json()["user_id"], hdr


@pytest.fixture
def flags():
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

    def _set(**kw):
        for k, v in kw.items():
            setattr(s, k, v)

    yield _set
    for k, v in orig.items():
        setattr(s, k, v)


def test_paraphrases_contradictory_and_temporary_mood_signals():
    # Paraphrases of single-focus / concise / reserved / processing space (NOT exact user test sentences!)
    s_focus, _, _, _ = analyze_message_behavior("Don't overwhelm me with a huge list; let's stick to one idea at a time.")
    assert any(s.signal_key == "conciseness" and s.evidence_value >= 80 for s in s_focus)

    s_space, _, _, _ = analyze_message_behavior("I'd rather cool off and step back before discussing this tension.")
    assert any(s.signal_key == "conflict_handling" and s.evidence_value <= 30 for s in s_space)

    s_multi, _, _, _ = analyze_message_behavior("Hit me with several actionable options all at once, be straightforward.")
    assert any(s.signal_key == "conciseness" and s.evidence_value <= 25 for s in s_multi)
    assert any(s.signal_key == "directness" and s.evidence_value >= 80 for s in s_multi)
    assert any(s.signal_key == "concrete_vs_abstract" and s.evidence_value >= 80 for s in s_multi)

    # Contradictory / nuanced ambivert statement MUST NOT push baseline EI harshly to either extreme
    s_contra, _, _, _ = analyze_message_behavior(
        "People assume I'm always shy, sometimes I need solitude when stressed, but I genuinely love meeting new people too."
    )
    ei_sigs = [s for s in s_contra if s.dimension_level == "baseline" and s.signal_key == "dim_ei"]
    assert len(ei_sigs) == 1 and ei_sigs[0].evidence_value == 50.0

    # Temporary energetic/good mood affects situational state, NOT permanent baseline
    s_mood, sit_mood, _, _ = analyze_message_behavior("I'm feeling playful and energetic today, let's keep things lively!")
    assert sit_mood.communication_tone == "energetic"
    assert sit_mood.frustration < 15.0
    assert not any(s.dimension_level == "baseline" for s in s_mood)

    # Meta-correction asking not to check understanding
    s_corr, _, w_corr, is_corr = analyze_message_behavior("Quit asking whether you understand me and stop sounding robotic.")
    assert is_corr is True and w_corr == 1.0
    assert any(s.signal_key == "reassurance_seeking" and s.evidence_value <= 25 for s in s_corr)


@pytest.mark.asyncio
async def test_fallback_templates_no_longer_repeat_therapist_cliches():
    local = LocalStructuredProvider()
    samples = [
        "I usually keep worries to myself and don't open up easily.",
        "I feel bored and want something interesting to talk about.",
        "Help me compare the pros and cons step by step.",
        "I had a disagreement with a close friend today.",
    ]
    for txt in samples:
        res = await local.generate(
            system_prompt="You are AI Harmony.",
            user_prompt=f"TASK: sanctuary\nMODE: reflect\nLATEST_MESSAGE: \"\"\"{txt}\"\"\"",
            json_mode=False,
        )
        low = res.text.lower()
        assert "am i understanding that" not in low, f"Found cliché in: {res.text}"
        assert "it sounds like" not in low, f"Found cliché in: {res.text}"


def test_controlled_comparison_scenarios_a_through_e(client, flags, monkeypatch):
    """
    Controlled A-E verification capturing the ACTUAL system_prompt & execution trace
    sent to CommunicationAgent for the exact same input message!
    """
    captured_prompts: list[str] = []
    orig_generate = prov_module.provider_router.generate

    async def _spy_generate(system_prompt: str, user_prompt: str, *args, **kwargs):
        if "NATURAL COMMUNICATION RULES:" in system_prompt:
            captured_prompts.append(system_prompt)
            # Ensure repetitive example phrase is completely gone from system prompt!
            assert "It sounds like you might be feeling" not in system_prompt
            assert "Am I understanding that correctly?" not in system_prompt
        return await orig_generate(system_prompt, user_prompt, *args, **kwargs)

    monkeypatch.setattr(prov_module.provider_router, "generate", _spy_generate)

    SAME_MSG = "I had an argument with my friend today. What should I do?"

    # Two distinct test accounts
    _, hdr_a = _setup_user(client, "ctrl_a@example.com", "ctrl_a", "Reflective A")
    _, hdr_b = _setup_user(client, "ctrl_b@example.com", "ctrl_b", "Direct B")
    room_a1 = client.post("/api/sanctuary/sessions", json={"title": "A Room 1", "mode": "reflect"}, headers=hdr_a).json()
    room_b1 = client.post("/api/sanctuary/sessions", json={"title": "B Room 1", "mode": "reflect"}, headers=hdr_b).json()

    # ---- Scenario A: Engine DISABLED ----
    flags(PERSONALITY_ENGINE_ENABLED=False)
    captured_prompts.clear()
    res_a = client.post(f"/api/messaging/rooms/{room_a1['id']}/messages", json={"content": SAME_MSG, "async_ai": False}, headers=hdr_a)
    assert res_a.status_code == 200
    tr_a = client.get(f"/api/harmony/rooms/{room_a1['id']}/interventions", headers=hdr_a).json()[0]["trace_json"]["personality"]
    assert tr_a["engine_enabled"] is False
    assert tr_a["effective_mode"] == "disabled"
    assert tr_a["inactive_reason"] == "flag_disabled"
    assert tr_a["strategy_passed_to_llm"] is False
    assert tr_a["background_learning"]["completed"] is False
    assert "ADAPTIVE RESPONSE STRATEGY" not in captured_prompts[-1]

    # ---- Consent-Missing Check: Engine ENABLED, NO consent ----
    flags(
        PERSONALITY_ENGINE_ENABLED=True,
        PERSONALITY_OBSERVATION_ONLY=False,
        PERSONALITY_PERSONALIZED_RESPONSES=True,
        PERSONALITY_ADAPTIVE_INTERVENTIONS=True,
        PERSONALITY_BEHAVIORAL_UPDATES_ENABLED=True,
    )
    res_nc = client.post(f"/api/messaging/rooms/{room_a1['id']}/messages", json={"content": SAME_MSG, "async_ai": False}, headers=hdr_a)
    assert res_nc.status_code == 200
    tr_nc = client.get(f"/api/harmony/rooms/{room_a1['id']}/interventions", headers=hdr_a).json()[0]["trace_json"]["personality"]
    assert tr_nc["engine_enabled"] is True
    assert tr_nc["effective_mode"] == "disabled"
    assert tr_nc["inactive_reason"] == "consent_missing"
    assert tr_nc["personalization_consent"] is False
    assert tr_nc["strategy_passed_to_llm"] is False
    assert tr_nc["background_learning"]["completed"] is False

    # Grant explicit opt-in consent for BOTH users + configure opposing profiles
    for hdr in (hdr_a, hdr_b):
        client.post("/api/users/me/consents", json={"scope": "personality_personalization", "granted": True}, headers=hdr)
        client.post("/api/users/me/consents", json={"scope": "personality_behavioral_learning", "granted": True}, headers=hdr)

    # Profile A: reflective / warm / concise / single-focus (INFP-leaning)
    ans_a = {q["id"]: (5 if (q["dimension"] in ("dim_sn", "dim_tf")) == (q["direction"] == 1) else 1) for q in ASSESSMENT_QUESTIONS}
    client.post("/api/personality/assessment/submit", json={"answers": ans_a, "apply_suggested_prefs": False}, headers=hdr_a)
    client.patch("/api/personality/preferences", json={"depth": "concise", "tone": "warm_empathetic", "structure": "flexible"}, headers=hdr_a)

    # Profile B: direct / detailed / structured / practical examples (ESTJ-leaning)
    ans_b = {q["id"]: (5 if (q["dimension"] in ("dim_ei", "dim_jp")) == (q["direction"] == 1) else 1) for q in ASSESSMENT_QUESTIONS}
    client.post("/api/personality/assessment/submit", json={"answers": ans_b, "apply_suggested_prefs": False}, headers=hdr_b)
    client.patch("/api/personality/preferences", json={"depth": "detailed", "tone": "direct_analytical", "structure": "structured", "reasoning": "examples"}, headers=hdr_b)

    # ---- Scenario B & C: Same message, Engine ENABLED, DIFFERENT profiles ----
    captured_prompts.clear()
    res_b1 = client.post(f"/api/messaging/rooms/{room_a1['id']}/messages", json={"content": SAME_MSG, "async_ai": False}, headers=hdr_a)
    sys_prompt_a = captured_prompts[-1]
    tr_b1 = client.get(f"/api/harmony/rooms/{room_a1['id']}/interventions", headers=hdr_a).json()[0]["trace_json"]["personality"]

    captured_prompts.clear()
    res_c1 = client.post(f"/api/messaging/rooms/{room_b1['id']}/messages", json={"content": SAME_MSG, "async_ai": False}, headers=hdr_b)
    sys_prompt_b = captured_prompts[-1]
    tr_c1 = client.get(f"/api/harmony/rooms/{room_b1['id']}/interventions", headers=hdr_b).json()[0]["trace_json"]["personality"]

    assert res_b1.status_code == 200 and res_c1.status_code == 200
    assert tr_b1["strategy_generated"] is True and tr_b1["strategy_passed_to_llm"] is True
    assert tr_b1["profile_loaded"] is True and tr_b1["background_learning"]["completed"] is True
    assert tr_c1["strategy_generated"] is True and tr_c1["strategy_passed_to_llm"] is True
    assert tr_c1["profile_loaded"] is True and tr_c1["background_learning"]["completed"] is True

    # Prove DIFFERENT adaptive strategies reached the LLM system prompt!
    assert "ADAPTIVE RESPONSE STRATEGY" in sys_prompt_a
    assert "ADAPTIVE RESPONSE STRATEGY" in sys_prompt_b
    assert sys_prompt_a != sys_prompt_b
    assert tr_b1["strategy_summary"]["explanation_depth"] == "concise"
    assert tr_c1["strategy_summary"]["explanation_depth"] == "detailed"
    assert tr_b1["strategy_summary"]["structure"] == "single_focus"
    assert tr_c1["strategy_summary"]["structure"] == "structured_bullets"
    assert "warm" in tr_b1["strategy_summary"]["tone"]
    assert "direct" in tr_c1["strategy_summary"]["tone"]
    # Neither prompt leaks 4-letter labels
    assert "INFP" not in sys_prompt_a and "ESTJ" not in sys_prompt_b

    # ---- Scenario D: User Correction persists ----
    client.post(
        f"/api/messaging/rooms/{room_a1['id']}/messages",
        json={"content": "Don't keep asking me whether you understand me. Just have a natural conversation with me.", "async_ai": False},
        headers=hdr_a,
    )
    prof_a_after = client.get("/api/personality/profile", headers=hdr_a).json()
    assert prof_a_after["declared_preferences"].get("avoid_check_ins") is True

    # ---- Scenario E: Brand-NEW conversation retains profile + correction! ----
    room_a2 = client.post("/api/sanctuary/sessions", json={"title": "A Brand New Room", "mode": "reflect"}, headers=hdr_a).json()
    captured_prompts.clear()
    res_e = client.post(
        f"/api/messaging/rooms/{room_a2['id']}/messages",
        json={"content": "I'm not sure how to handle a messy project deadline.", "async_ai": False},
        headers=hdr_a,
    )
    assert res_e.status_code == 200
    sys_prompt_e = captured_prompts[-1]
    tr_e = client.get(f"/api/harmony/rooms/{room_a2['id']}/interventions", headers=hdr_a).json()[0]["trace_json"]["personality"]
    assert tr_e["profile_loaded"] is True
    assert tr_e["profile_version"] >= prof_a_after["version"]
    assert tr_e["strategy_summary"]["check_understanding"] is False
    assert "CHECK_UNDERSTANDING: no" in sys_prompt_e

    print("\n=== CONTROLLED COMPARISON SUMMARY (A-E) ===")
    print("A (Disabled):   mode=", tr_a["effective_mode"], "reason=", tr_a["inactive_reason"], "passed=", tr_a["strategy_passed_to_llm"], "bg=", tr_a["background_learning"])
    print("No-Consent:     mode=", tr_nc["effective_mode"], "reason=", tr_nc["inactive_reason"], "passed=", tr_nc["strategy_passed_to_llm"], "bg=", tr_nc["background_learning"])
    print("B (Profile A):  depth=", tr_b1["strategy_summary"]["explanation_depth"], "struct=", tr_b1["strategy_summary"]["structure"], "tone=", tr_b1["strategy_summary"]["tone"], "bg=", tr_b1["background_learning"])
    print("C (Profile B):  depth=", tr_c1["strategy_summary"]["explanation_depth"], "struct=", tr_c1["strategy_summary"]["structure"], "tone=", tr_c1["strategy_summary"]["tone"], "bg=", tr_c1["background_learning"])
    print("D/E (New Room): ver=", tr_e["profile_version"], "check_understanding=", tr_e["strategy_summary"]["check_understanding"], "passed=", tr_e["strategy_passed_to_llm"])
