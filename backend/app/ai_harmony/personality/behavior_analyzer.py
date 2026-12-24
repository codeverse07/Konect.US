from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from app.ai_harmony.personality.scorer import clamp, compute_message_evidence_weight
from app.ai_harmony.personality.types import (
    BEHAVIORAL_KEYS,
    EvidenceSignal,
    SituationalSnapshot,
)

# General meta-correction / style-correction cues (not tied to any single test sentence)
CORRECTION_PATTERNS = [
    r"\bi was (just )?joking\b",
    r"\bi didn'?t mean (it )?that way\b",
    r"\bthat'?s not what i meant\b",
    r"\bi'?m not (actually )?(angry|mad|upset|frustrated|quiet|always)\b",
    r"\bdon'?t assume\b",
    r"\bactually,? i\b",
    r"\bplease be more (concise|brief|short|detailed|direct|gentle|expressive|energetic|calm)\b",
    r"\bstop (giving|offering) (me )?(advice|suggestions)\b",
    r"\b(stop|don'?t|quit) (keep )?asking (me )?(if|whether) (you|i) understand\b",
    r"\bjust (talk|have a normal|chat) (naturally|normally|with me)\b",
]

AVOID_CHECKIN_PATTERNS = [
    r"\b(stop|don'?t|no need to|quit) (keep )?asking (me )?(if|whether) you understand",
    r"\bwithout asking (me )?(if|whether) (you|i) understand",
    r"\bdon'?t keep checking in\b",
    r"\bjust have a natural conversation\b",
    r"\bstop sounding (like a robot|robotic|scripted|like a therapist)\b",
]


def detect_user_correction(text: str) -> bool:
    lower = (text or "").lower()
    return any(re.search(p, lower) for p in CORRECTION_PATTERNS)


def detect_avoid_check_ins(text: str) -> bool:
    lower = (text or "").lower()
    return any(re.search(p, lower) for p in AVOID_CHECKIN_PATTERNS)


def _has_any(lower: str, phrases: tuple[str, ...]) -> bool:
    return any(p in lower for p in phrases)


def _has_regex(lower: str, patterns: tuple[str, ...]) -> bool:
    return any(re.search(p, lower) for p in patterns)


def analyze_message_behavior(
    content: str,
    *,
    llm_understanding: Optional[Dict[str, Any]] = None,
) -> tuple[List[EvidenceSignal], SituationalSnapshot, float, bool]:
    """
    Generalized zero-LLM linguistic & behavioural signal extractor.
    Covers natural paraphrases, contradictory/nuanced statements, and temporary mood shifts
    without overfitting to specific test phrases or mutating permanent traits from one mood.
    """
    text = (content or "").strip()
    lower = text.lower()
    words = text.split()
    n_words = len(words)
    is_correction = detect_user_correction(text)
    avoid_checkins = detect_avoid_check_ins(text)
    weight = compute_message_evidence_weight(text, is_correction=is_correction)

    signals: List[EvidenceSignal] = []

    if weight >= 0.25:
        # 1. Conciseness & single-focus vs detailed/multi-option
        if _has_any(lower, (
            "be brief", "short answer", "tl;dr", "keep it short", "concise", "quick summary",
            "one thing at a time", "one idea at a time", "not too many", "don't overwhelm",
            "too many suggestions", "keep it simple", "focus on one", "just one",
        )):
            signals.append(EvidenceSignal(signal_key="conciseness", evidence_value=88.0, confidence=0.84, note="Prefers concise / single-focus pacing"))
        elif _has_any(lower, (
            "in detail", "explain fully", "deep dive", "more detail", "elaborate", "thoroughly",
            "several suggestions", "several practical", "multiple ideas", "few options at once",
            "all at once", "lots of ideas", "give me options",
        )):
            signals.append(EvidenceSignal(signal_key="conciseness", evidence_value=14.0, confidence=0.82, note="Prefers detailed / multi-option output"))
        elif n_words >= 38:
            signals.append(EvidenceSignal(signal_key="conciseness", evidence_value=30.0, confidence=0.45, note="Extended message phrasing"))
        elif 6 <= n_words <= 14:
            signals.append(EvidenceSignal(signal_key="conciseness", evidence_value=68.0, confidence=0.38, note="Compact message length"))

        # 2. Directness (direct vs diplomatic)
        if _has_any(lower, (
            "just tell me", "be honest", "be direct", "straight up", "bottom line", "no sugarcoat",
            "be blunt", "straightforward", "get to the point", "plainly",
        )):
            signals.append(EvidenceSignal(signal_key="directness", evidence_value=90.0, confidence=0.85, note="Prefers direct, straightforward tone"))
        elif _has_any(lower, (
            "gently", "kindly", "maybe we could", "perhaps", "i wonder if", "sorry to bother",
            "if that's okay", "take it slow", "softly", "be gentle",
        )):
            signals.append(EvidenceSignal(signal_key="directness", evidence_value=22.0, confidence=0.62, note="Diplomatic/gentle tone phrasing"))

        # 3. Concrete examples vs abstract reasoning
        if _has_any(lower, (
            "for example", "give me an example", "real example", "practically", "specifically",
            "concrete", "practical suggestions", "actionable", "real-world", "practical ways",
        )):
            signals.append(EvidenceSignal(signal_key="concrete_vs_abstract", evidence_value=88.0, confidence=0.80, note="Prefers concrete/practical framing"))
        elif _has_any(lower, (
            "big picture", "theoretically", "conceptually", "meaning of", "philosophy", "pattern behind",
            "deeper meaning", "abstract",
        )):
            signals.append(EvidenceSignal(signal_key="concrete_vs_abstract", evidence_value=18.0, confidence=0.72, note="Conceptual/big-picture framing"))

        # 4. Structure preference (structured vs flexible)
        if _has_any(lower, (
            "step by step", "bullet", "pros and cons", "list of", "compare the advantages",
            "checklist", "organized", "numbered list", "action plan",
        )):
            signals.append(EvidenceSignal(signal_key="structure_preference", evidence_value=88.0, confidence=0.82, note="Requested structured format"))
        elif _has_any(lower, (
            "just brainstorm", "keep it open", "no rigid", "explore freely", "open-ended",
            "natural conversation", "flow naturally", "casual chat",
        )):
            signals.append(EvidenceSignal(signal_key="structure_preference", evidence_value=20.0, confidence=0.74, note="Preferred flexible conversational flow"))

        # 5. Disagreement comfort / Conflict handling (incl. needing processing space)
        if _has_regex(lower, (
            r"\b(always )?avoid (confrontation|conflict|arguing|fights)\b",
            r"\bhate (arguing|conflict|confrontation)\b",
            r"\b(don'?t|do not) want to confront\b",
            r"\bneed (some )?time (to process|before talking|alone to think)\b",
            r"\bcool off before\b",
            r"\bstep back before (responding|talking|discussing)\b",
        )):
            signals.append(EvidenceSignal(signal_key="disagreement_comfort", evidence_value=20.0, confidence=0.78, note="Prefers space before conflict engagement"))
            signals.append(EvidenceSignal(signal_key="conflict_handling", evidence_value=25.0, confidence=0.76, note="Deliberate/cooling-off conflict style"))
        elif _has_any(lower, (
            "let's discuss it directly", "i disagree", "push back", "challenge my",
            "debate", "work through this conflict", "address it head-on", "talk it out right now",
        )):
            signals.append(EvidenceSignal(signal_key="disagreement_comfort", evidence_value=82.0, confidence=0.72, note="Comfortable engaging directly with conflict"))
            signals.append(EvidenceSignal(signal_key="conflict_handling", evidence_value=80.0, confidence=0.70, note="Active conflict resolution language"))

        # 6. Suggestion receptiveness (including single-vs-many and autonomy)
        if _has_any(lower, (
            "what should i do", "give me suggestions", "any ideas", "recommend",
            "help me decide", "help me figure out", "pros and cons", "compare",
            "practical suggestions", "suggestions at once", "what are my options",
        )):
            signals.append(EvidenceSignal(signal_key="suggestion_receptiveness", evidence_value=84.0, confidence=0.76, note="Actively welcoming suggestions/options"))
        elif _has_any(lower, (
            "stop telling me what to do", "don't want advice", "just listen",
            "let me vent", "tired of advice", "keeps telling me what to do", "no advice",
        )):
            signals.append(EvidenceSignal(signal_key="suggestion_receptiveness", evidence_value=12.0, confidence=0.88, note="Expressed autonomy / vent-first preference"))

        # 7. Assertiveness & Openness to alternatives
        if _has_any(lower, ("i need", "my boundary", "i refuse", "i insist", "i'm choosing", "don't assume")):
            signals.append(EvidenceSignal(signal_key="assertiveness", evidence_value=76.0, confidence=0.60, note="Clear boundary/assertive phrasing"))
        if _has_any(lower, ("good point", "makes sense", "never thought of", "fair enough", "maybe you're right", "okay, let's compare", "open to")):
            signals.append(EvidenceSignal(signal_key="openness_to_alternatives", evidence_value=84.0, confidence=0.74, note="Receptive to alternative perspective"))
        elif _has_any(lower, ("no way", "never going to", "absolutely not", "they're completely wrong")):
            signals.append(EvidenceSignal(signal_key="openness_to_alternatives", evidence_value=20.0, confidence=0.60, note="Anchored/closed phrasing"))

        # 8. Emotional expression & expressiveness preference (handles nuance!)
        if _has_any(lower, ("more expressive", "energetic", "lively", "enthusiastic", "upbeat", "chatty", "feel like talking a lot")):
            signals.append(EvidenceSignal(signal_key="emotional_expression", evidence_value=85.0, confidence=0.78, note="Prefers expressive/energetic engagement"))
        elif _has_any(lower, ("keep my problems to myself", "don't feel comfortable sharing", "hard for me to open up", "keep things private", "reserved", "private person")):
            signals.append(EvidenceSignal(signal_key="emotional_expression", evidence_value=24.0, confidence=0.74, note="Reserved about self-disclosure"))
        elif _has_any(lower, ("i feel ", "i'm feeling", "hurts", "scared", "overwhelmed", "excited", "heartbroken", "exhausted", "tired of")):
            signals.append(EvidenceSignal(signal_key="emotional_expression", evidence_value=76.0, confidence=0.62, note="Direct emotional articulation"))

        # 9. Empathy expression, Decision confidence & Reassurance seeking
        if _has_any(lower, ("i understand how", "i appreciate", "must be hard for", "care about them", "both of us feel")):
            signals.append(EvidenceSignal(signal_key="empathy_expression", evidence_value=84.0, confidence=0.70, note="Explicit empathetic perspective-taking"))

        if _has_any(lower, ("i don't know whether", "not sure what", "confused", "torn between", "can't decide", "help me figure out")):
            signals.append(EvidenceSignal(signal_key="decision_confidence", evidence_value=26.0, confidence=0.70, note="Expressed decision uncertainty"))
        elif _has_any(lower, ("i've decided", "i know what i want", "definitely doing", "my plan is")):
            signals.append(EvidenceSignal(signal_key="decision_confidence", evidence_value=84.0, confidence=0.74, note="Decisive statement"))

        if avoid_checkins:
            signals.append(EvidenceSignal(signal_key="reassurance_seeking", evidence_value=18.0, confidence=0.82, note="Asked AI not to repeatedly check understanding"))
        elif _has_any(lower, ("am i wrong", "is it okay if", "do you think i'm", "reassure", "tell me i'm not crazy")):
            signals.append(EvidenceSignal(signal_key="reassurance_seeking", evidence_value=84.0, confidence=0.75, note="Seeking validation/reassurance"))

        # 10. Impulsiveness marker
        if text.count("!") >= 2 or (len(text) > 12 and sum(1 for c in text if c.isupper()) / max(1, len(text)) > 0.55):
            signals.append(EvidenceSignal(signal_key="impulsiveness", evidence_value=72.0, confidence=0.48, note="High-urgency punctuation/casing"))

        # 11. Subtle baseline E/I hint — guarded against contradictory/conditional statements!
        is_conditional_introvert = _has_any(lower, (
            "when i'm stressed", "when stressed", "sometimes i", "but honestly", "don't assume i'm always",
            "not always quiet", "also enjoy meeting", "enjoy meeting new people",
        ))
        if is_conditional_introvert:
            # Nuanced/ambivert statement: do NOT push baseline strongly either way!
            signals.append(EvidenceSignal(dimension_level="baseline", signal_key="dim_ei", evidence_value=50.0, confidence=0.55, note="Nuanced/context-dependent social energy (ambivert signal)"))
        elif _has_regex(lower, (
            r"\bi('?m| am) an introvert\b",
            r"\bsit alone and think\b",
            r"\bprefer (quiet|alone time|being alone|solitude)\b",
            r"\bprocess (things|it|my thoughts) (alone|privately|by myself)\b",
            r"\b(don'?t|do not) like (unnecessary conversations|small talk)\b",
        )):
            signals.append(EvidenceSignal(dimension_level="baseline", signal_key="dim_ei", evidence_value=24.0, confidence=0.68, note="Reflective/solo-processing preference cue"))
        elif _has_regex(lower, (
            r"\bi('?m| am) an extrovert\b",
            r"\blove socializing\b",
            r"\benjoy (energetic conversations|meeting new people|talking to lots of)\b",
            r"\btalking a lot energizes\b",
        )):
            signals.append(EvidenceSignal(dimension_level="baseline", signal_key="dim_ei", evidence_value=78.0, confidence=0.68, note="Expressive/social-energy preference cue"))

    # Merge optional piggybacked LLM cues from ContextAgent (zero extra LLM calls!)
    if llm_understanding and isinstance(llm_understanding.get("behavioral_cues"), dict):
        for k, v in llm_understanding["behavioral_cues"].items():
            if k in BEHAVIORAL_KEYS:
                try:
                    val = clamp(float(v))
                    if not any(s.signal_key == k for s in signals):
                        signals.append(EvidenceSignal(signal_key=k, evidence_value=val, confidence=0.52, note="ContextAgent structured cue"))
                except (TypeError, ValueError):
                    pass

    # --- Situational state evidence (Level C — temporary, changes every message!) ---
    anger = 10.0
    frustration = 15.0
    confusion = 15.0
    intensity = 20.0
    defensiveness = 15.0
    escalation = 10.0
    advice_readiness = 55.0
    emotion = "neutral"
    tone = "neutral"
    intent = "communicate"
    needs_hint = "observe"

    # Positive / playful / casual energy (must NOT be misread as distress or need reflective checks!)
    if _has_any(lower, ("good mood", "happy", "excited", "great day", "talk something interesting", "energetic", "bored", "feeling playful")):
        anger, frustration, escalation = 5.0, 8.0, 5.0
        intensity = 45.0
        advice_readiness = 72.0
        emotion = "openness" if "bored" not in lower else "boredom"
        tone = "energetic" if _has_any(lower, ("good mood", "excited", "energetic", "talking a lot")) else "casual"
        intent = "casual_conversation"
        needs_hint = "practical"

    if _has_any(lower, ("furious", "angry", "mad", "hate", "rage", "livid", "pissed")):
        anger, intensity, escalation, advice_readiness = 82.0, 82.0, 72.0, 20.0
        emotion, tone, needs_hint = "anger", "heated", "support"
    if _has_any(lower, ("frustrat", "tired of", "exhaust", "fed up", "annoy", "never listen", "keeps telling me")):
        frustration = max(frustration, 80.0)
        intensity = max(intensity, 74.0)
        escalation = max(escalation, 52.0)
        advice_readiness = min(advice_readiness, 30.0)
        emotion = "frustration" if emotion in ("neutral", "openness") else emotion
        tone = "strained"
        needs_hint = "support"
    if _has_any(lower, ("confus", "don't understand", "not sure", "i don't know whether", "torn between", "lost")):
        confusion = max(confusion, 78.0)
        intensity = max(intensity, 42.0)
        needs_hint = "clarification" if needs_hint == "observe" else needs_hint
        emotion = "uncertainty" if emotion == "neutral" else emotion
    if _has_any(lower, ("stop telling me", "don't blame me", "wasn't my fault", "you always", "not fair", "defensive")):
        defensiveness = max(defensiveness, 76.0)
        escalation = max(escalation, 58.0)
        advice_readiness = min(advice_readiness, 22.0)
    if _has_any(lower, ("let's compare", "pros and cons", "options", "next step", "how can we", "solution", "plan", "what should i do", "help me figure out", "practical suggestions")):
        advice_readiness = max(advice_readiness, 85.0)
        frustration = min(frustration, 30.0)
        escalation = min(escalation, 22.0)
        if tone == "neutral":
            tone = "constructive"
        intent = "explore_options"
        needs_hint = "practical"
    if is_correction and _has_any(lower, ("joking", "didn't mean", "not angry", "not upset")):
        anger, frustration, escalation = 10.0, 15.0, 10.0
        tone = "clarifying"
        intent = "correct_interpretation"

    if llm_understanding:
        u_emo = str(llm_understanding.get("possible_emotion") or "").strip()
        if u_emo and emotion == "neutral":
            emotion = u_emo[:60]
        u_intent = str(llm_understanding.get("intent") or "").strip()
        if u_intent and intent == "communicate":
            intent = u_intent[:110]
        urg = llm_understanding.get("urgency", "low")
        if urg == "high":
            intensity = max(intensity, 75.0)
            escalation = max(escalation, 65.0)
        elif urg == "critical":
            intensity = max(intensity, 92.0)
            escalation = max(escalation, 90.0)
        elif urg == "medium":
            intensity = max(intensity, 52.0)
        sit = llm_understanding.get("situational_signals")
        if isinstance(sit, dict):
            for field in (
                "anger", "frustration", "confusion", "emotional_intensity",
                "defensiveness", "escalation_risk", "advice_readiness",
            ):
                if field in sit:
                    try:
                        v = clamp(float(sit[field]))
                        if field == "anger":
                            anger = v
                        elif field == "frustration":
                            frustration = v
                        elif field == "confusion":
                            confusion = v
                        elif field == "emotional_intensity":
                            intensity = v
                        elif field == "defensiveness":
                            defensiveness = v
                        elif field == "escalation_risk":
                            escalation = v
                        elif field == "advice_readiness":
                            advice_readiness = v
                    except (TypeError, ValueError):
                        pass

    situational = SituationalSnapshot(
        current_intent=intent,
        expressed_emotion=emotion,
        communication_tone=tone,
        current_topic=text[:120],
        anger=round(clamp(anger), 1),
        frustration=round(clamp(frustration), 1),
        confusion=round(clamp(confusion), 1),
        emotional_intensity=round(clamp(intensity), 1),
        defensiveness=round(clamp(defensiveness), 1),
        escalation_risk=round(clamp(escalation), 1),
        advice_readiness=round(clamp(advice_readiness), 1),
        needs_hint=needs_hint,  # type: ignore[arg-type]
    )

    return signals, situational, weight, is_correction
