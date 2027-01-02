from __future__ import annotations

import json
from typing import Any, Dict, List

from app.ai_harmony.providers import extract_json_object, provider_router


async def analyze_private_perspective(
    raw_narrative: str, feelings_stated: str, core_needs: str, mode: str, style_block: str = ""
) -> Dict[str, Any]:
    """
    Used ONLY inside a single participant's private perspective space.
    Identifies concerns neutrally and drafts a reframed summary for the user to review & edit
    before granting consent to share.
    """
    system_prompt = (
        "You are Konect.US Private Perspective Coach. Help this individual clarify their perspective "
        "in a calm, neutral, non-blaming way so they can decide what to share.\n"
        "Return JSON: {concerns (list of str), neutral_reframe (str), confidence (0..1)}."
    )
    user_prompt = (
        f"TASK: reframe_perspective\n"
        f"MODE: {mode}\n"
        f"CONTENT: \"\"\"{raw_narrative}\"\"\"\n"
        f"FEELINGS: \"\"\"{feelings_stated}\"\"\"\n"
        f"NEEDS: \"\"\"{core_needs}\"\"\""
    )
    if style_block:
        user_prompt += f"\nRESPONSE_STYLE_DIRECTIVES:\n{style_block}"
    res = await provider_router.generate(system_prompt, user_prompt, temperature=0.35, json_mode=True)
    parsed = extract_json_object(res.text) or {}

    concerns = [str(c) for c in parsed.get("concerns", [])][:4]
    if not concerns:
        concerns = ["desire to be heard and understood clearly"]
    reframe = str(
        parsed.get(
            "neutral_reframe",
            f"I want to share my perspective openly: {raw_narrative[:240]}",
        )
    )
    conf = float(min(1.0, max(0.0, parsed.get("confidence", 0.7))))
    return {
        "concerns": concerns,
        "neutral_reframe": reframe,
        "confidence": conf,
        "provider": res.provider,
        "model": res.model,
    }


async def discover_common_ground(
    shared_items: List[Dict[str, Any]], topic: str, mode: str
) -> Dict[str, Any]:
    """
    Discovers potential common ground STRICTLY from explicitly consented SharedApprovedInfo items.
    """
    formatted = "\n".join(
        f"- Summary: {s['approved_summary']} | Needs: {s.get('shared_needs', [])}"
        for s in shared_items
    )
    system_prompt = (
        "You are Konect.US Common Ground Synthesizer. Using ONLY the consented shared summaries below, "
        "identify realistic points of common ground without fabricating agreement.\n"
        "Return JSON: {common_ground_points (list of 2-4 strings), summary (str)}."
    )
    user_prompt = (
        f"TASK: common_ground\n"
        f"MODE: {mode}\n"
        f"TOPIC: {topic}\n"
        f"CONSENTED_ITEMS:\n{formatted}"
    )
    res = await provider_router.generate(system_prompt, user_prompt, temperature=0.3, json_mode=True)
    parsed = extract_json_object(res.text) or {}
    points = [str(p) for p in parsed.get("common_ground_points", [])][:4]
    if not points:
        points = [
            "Both participants chose to engage constructively in a shared space.",
            "Both want clarity on expectations and mutual respect.",
        ]
    summary = str(parsed.get("summary", "Shared foundation identified from your consented perspectives."))
    return {"common_ground_points": points, "summary": summary}


async def reflect_on_journal(title: str, content: str, mood_tag: str, style_block: str = "") -> str:
    system_prompt = (
        "You are NIA (Namastey Intelligence Assistant) inside the user's private space. Offer a warm, human, "
        "brief (1-2 sentences) reflection on this journal entry. Never diagnose or sound robotic."
    )
    user_prompt = f"TASK: sanctuary\nMODE: reflect\nTITLE: {title}\nMOOD: {mood_tag}\nLATEST_MESSAGE: \"\"\"{content}\"\"\""
    if style_block:
        user_prompt += f"\nRESPONSE_STYLE_DIRECTIVES:\n{style_block}"
    res = await provider_router.generate(
        system_prompt, user_prompt, temperature=0.55, json_mode=False, max_tokens=220, reasoning_effort="low"
    )
    return res.text.strip()


async def generate_sanctuary_insight(messages_text: List[str]) -> Dict[str, Any]:
    joined = "\n".join(f"- {m[:300]}" for m in messages_text[-12:])
    system_prompt = (
        "Summarize the user's private reflection themes gently and clearly. "
        "Return JSON: {title (str), summary (str), themes (list of 2-4 short tags)}."
    )
    user_prompt = f"TASK: sanctuary_insight\nMODE: reflect\nLATEST_MESSAGE:\n{joined}"
    res = await provider_router.generate(system_prompt, user_prompt, temperature=0.3, json_mode=True)
    parsed = extract_json_object(res.text) or {}
    return {
        "title": str(parsed.get("title", "Personal Reflection Summary")),
        "summary": str(parsed.get("summary", "You explored recurring feelings and values around being heard and staying grounded.")),
        "themes": [str(t) for t in parsed.get("themes", ["clarity", "self-reflection"])][:4],
    }
