from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import httpx

from app.core.config import get_settings

logger = logging.getLogger("konect.harmony.providers")


@dataclass
class LLMResult:
    text: str
    provider: str
    model: str
    token_count: int = 0
    latency_ms: int = 0
    is_fallback: bool = False


_shared_http_client: Optional[httpx.AsyncClient] = None


def _get_shared_http_client() -> httpx.AsyncClient:
    """Reuse persistent keep-alive connections to avoid paying a fresh TCP/TLS handshake per LLM turn."""
    global _shared_http_client
    if _shared_http_client is None or _shared_http_client.is_closed:
        _shared_http_client = httpx.AsyncClient(
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10, keepalive_expiry=60.0),
            timeout=httpx.Timeout(connect=5.0, read=25.0, write=10.0, pool=5.0),
        )
    return _shared_http_client


class BaseLLMProvider(ABC):
    name: str = "base"
    model: str = "unknown"

    @abstractmethod
    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.4,
        json_mode: bool = False,
        max_tokens: Optional[int] = None,
        reasoning_effort: Optional[str] = None,
    ) -> LLMResult:
        raise NotImplementedError

    async def health_check(self) -> Dict[str, Any]:
        return {"provider": self.name, "model": self.model, "configured": True}


class OpenAICompatibleProvider(BaseLLMProvider):
    def __init__(self, api_key: str, base_url: str, model: str, timeout: int = 20):
        self.name = "openai"
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.4,
        json_mode: bool = False,
        max_tokens: Optional[int] = None,
        reasoning_effort: Optional[str] = None,
    ) -> LLMResult:
        start = time.monotonic()
        is_reasoning_model = any(tok in self.model.lower() for tok in ("gpt-oss", "o1-", "o3-", "o4-"))
        is_groq = "groq.com" in self.base_url.lower()
        payload: Dict[str, Any] = {
            "model": self.model,
            "temperature": temperature,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        if max_tokens is not None:
            if is_reasoning_model:
                # Reasoning models share completion budget between thinking and visible text.
                payload["max_completion_tokens"] = max(220, int(max_tokens))
            else:
                payload["max_tokens"] = int(max_tokens)
        if reasoning_effort and is_reasoning_model:
            payload["reasoning_effort"] = reasoning_effort
        elif is_groq and is_reasoning_model:
            payload["reasoning_effort"] = "low"

        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        req_timeout = httpx.Timeout(connect=4.0, read=float(self.timeout), write=8.0, pool=4.0)
        client = _get_shared_http_client()
        resp = None
        for attempt in range(2):
            resp = await client.post(
                f"{self.base_url}/chat/completions",
                json=payload,
                headers=headers,
                timeout=req_timeout,
            )
            if resp.status_code == 400:
                body_lower = (resp.text or "").lower()
                adjusted = False
                if "response_format" in payload and "response_format" in body_lower:
                    payload.pop("response_format", None)
                    adjusted = True
                if "reasoning_effort" in payload and "reasoning" in body_lower:
                    payload.pop("reasoning_effort", None)
                    adjusted = True
                if "max_completion_tokens" in payload and "max_completion_tokens" in body_lower:
                    val = payload.pop("max_completion_tokens")
                    payload["max_tokens"] = val
                    adjusted = True
                if "response_format" in payload and not adjusted:
                    payload.pop("response_format", None)
                    adjusted = True
                if adjusted:
                    resp = await client.post(
                        f"{self.base_url}/chat/completions",
                        json=payload,
                        headers=headers,
                        timeout=req_timeout,
                    )
            if resp.status_code in (429, 500, 502, 503, 504) and attempt == 0:
                await asyncio.sleep(0.35)
                continue
            break
        resp.raise_for_status()
        data = resp.json()
        text = (data["choices"][0]["message"].get("content") or "").strip()
        if not text:
            raise ValueError("OpenAI-compatible provider returned empty content.")
        tokens = int(data.get("usage", {}).get("total_tokens", 0))
        return LLMResult(
            text=text,
            provider=self.name,
            model=self.model,
            token_count=tokens,
            latency_ms=int((time.monotonic() - start) * 1000),
        )


class GeminiProvider(BaseLLMProvider):
    def __init__(self, api_key: str, model: str, timeout: int = 20):
        self.name = "gemini"
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.4,
        json_mode: bool = False,
        max_tokens: Optional[int] = None,
        reasoning_effort: Optional[str] = None,
    ) -> LLMResult:
        start = time.monotonic()
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent?key={self.api_key}"
        gen_cfg: Dict[str, Any] = {"temperature": temperature}
        if json_mode:
            gen_cfg["responseMimeType"] = "application/json"
        if max_tokens is not None:
            gen_cfg["maxOutputTokens"] = int(max_tokens)
        if "2.5" in self.model:
            gen_cfg["thinkingConfig"] = {"thinkingBudget": 0}
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": gen_cfg,
        }
        req_timeout = httpx.Timeout(connect=4.0, read=float(self.timeout), write=8.0, pool=4.0)
        client = _get_shared_http_client()
        resp = await client.post(url, json=payload, timeout=req_timeout)
        if resp.status_code == 400 and "thinkingConfig" in gen_cfg:
            gen_cfg.pop("thinkingConfig", None)
            resp = await client.post(url, json=payload, timeout=req_timeout)
        resp.raise_for_status()
        data = resp.json()
        candidates = data.get("candidates", [])
        text = candidates[0]["content"]["parts"][0]["text"]
        tokens = int(data.get("usageMetadata", {}).get("totalTokenCount", 0))
        return LLMResult(
            text=text,
            provider=self.name,
            model=self.model,
            token_count=tokens,
            latency_ms=int((time.monotonic() - start) * 1000),
        )


class AnthropicProvider(BaseLLMProvider):
    def __init__(self, api_key: str, model: str, timeout: int = 20):
        self.name = "anthropic"
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.4,
        json_mode: bool = False,
        max_tokens: Optional[int] = None,
        reasoning_effort: Optional[str] = None,
    ) -> LLMResult:
        start = time.monotonic()
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        payload = {
            "model": self.model,
            "max_tokens": int(max_tokens) if max_tokens is not None else 400,
            "temperature": temperature,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        req_timeout = httpx.Timeout(connect=4.0, read=float(self.timeout), write=8.0, pool=4.0)
        client = _get_shared_http_client()
        resp = await client.post("https://api.anthropic.com/v1/messages", json=payload, headers=headers, timeout=req_timeout)
        resp.raise_for_status()
        data = resp.json()
        text = "".join(block.get("text", "") for block in data.get("content", []))
        usage = data.get("usage", {})
        tokens = int(usage.get("input_tokens", 0)) + int(usage.get("output_tokens", 0))
        return LLMResult(
            text=text,
            provider=self.name,
            model=self.model,
            token_count=tokens,
            latency_ms=int((time.monotonic() - start) * 1000),
        )


_ollama_reach_cache: Dict[str, tuple[float, bool]] = {}


class OllamaProvider(BaseLLMProvider):
    def __init__(self, base_url: str, model: str, timeout: int = 20):
        self.name = "ollama"
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    async def is_reachable(self) -> bool:
        now = time.monotonic()
        cached = _ollama_reach_cache.get(self.base_url)
        if cached and (now - cached[0]) < 30.0:
            return cached[1]
        ok = False
        try:
            client = _get_shared_http_client()
            r = await client.get(f"{self.base_url}/api/tags", timeout=httpx.Timeout(0.4))
            ok = r.status_code == 200
        except Exception:
            ok = False
        _ollama_reach_cache[self.base_url] = (now, ok)
        return ok

    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.4,
        json_mode: bool = False,
        max_tokens: Optional[int] = None,
        reasoning_effort: Optional[str] = None,
    ) -> LLMResult:
        start = time.monotonic()
        options: Dict[str, Any] = {"temperature": temperature}
        if max_tokens is not None:
            options["num_predict"] = int(max_tokens)
        payload: Dict[str, Any] = {
            "model": self.model,
            "stream": False,
            "options": options,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if json_mode:
            payload["format"] = "json"
        req_timeout = httpx.Timeout(connect=3.0, read=float(self.timeout), write=8.0, pool=4.0)
        client = _get_shared_http_client()
        resp = await client.post(f"{self.base_url}/api/chat", json=payload, timeout=req_timeout)
        resp.raise_for_status()
        data = resp.json()
        text = data["message"]["content"]
        tokens = int(data.get("eval_count", 0)) + int(data.get("prompt_eval_count", 0))
        return LLMResult(
            text=text,
            provider=self.name,
            model=self.model,
            token_count=tokens,
            latency_ms=int((time.monotonic() - start) * 1000),
        )


class LocalStructuredProvider(BaseLLMProvider):
    """
    Transparent rule-and-NLP-grounded local engine used only when no external LLM API
    or running Ollama instance is available, or when explicitly selected as fallback.
    Produces structured JSON or empathetic, uncertainty-aware responses grounded in the
    supplied context rather than faking a cloud model.
    """

    def __init__(self):
        self.name = "local_fallback"
        self.model = "konect-structured-nlp-v1"

    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.3,
        json_mode: bool = False,
        max_tokens: Optional[int] = None,
        reasoning_effort: Optional[str] = None,
    ) -> LLMResult:
        start = time.monotonic()
        # Extract the latest user message/topic from the structured prompt
        latest = _extract_field(user_prompt, "LATEST_MESSAGE") or _extract_field(user_prompt, "CONTENT") or user_prompt[-400:]
        mode = (_extract_field(user_prompt, "MODE") or "understand").lower()
        task = (_extract_field(user_prompt, "TASK") or "").lower()
        lower = latest.lower()

        # Grounded emotion & signal detection
        emotion, alt_emotion, conf, evidence = _analyze_signals(lower, latest)

        if json_mode or "return json" in system_prompt.lower():
            if "situation_understanding" in task:
                disagreement = any(
                    k in lower
                    for k in ["disagree", "never listen", "argue", "arguing", "unfair", "unheard", "every time i"]
                )
                misunderstanding = any(
                    k in lower
                    for k in ["not what i meant", "don't understand", "misunderstand", "trying to say", "you assumed"]
                )
                explicit_help = any(k in lower for k in ["@nia", "@harmony", "@ai", "ai help", "help us"])
                has_need = disagreement or misunderstanding or explicit_help
                payload = {
                    "intent": "seek_understanding" if mode == "understand" else ("resolve_conflict" if mode == "resolve" else "connect_or_reflect"),
                    "user_needs": _infer_needs(lower),
                    "possible_emotion": emotion,
                    "confidence": conf,
                    "evidence": evidence,
                    "alternative_interpretation": alt_emotion,
                    "recommended_action": "ask_clarification" if (misunderstanding or disagreement) else ("explore_common_ground" if mode == "resolve" else "observe"),
                    "disagreements": ["perceived mismatch in expectations or communication style"] if disagreement else [],
                    "misunderstandings": ["one or both sides may not feel heard on intent"] if misunderstanding else [],
                    "repetitive_discussion": False,
                    "intervention_opportunity": has_need,
                    "urgency": "medium" if disagreement else "low",
                }
                text = json.dumps(payload)
            elif "reframe_perspective" in task:
                concerns = _extract_concerns(latest)
                reframe = (
                    f"From this participant's perspective, there appears to be a desire to feel heard around: "
                    f"{'; '.join(concerns)}. It may help to clarify core needs before jumping to conclusions."
                )
                payload = {
                    "concerns": concerns,
                    "neutral_reframe": reframe,
                    "confidence": conf,
                }
                text = json.dumps(payload)
            elif "common_ground" in task:
                payload = {
                    "common_ground_points": [
                        "Both participants are investing time to clarify their perspective respectfully.",
                        "Both appear to value feeling heard and reducing recurring misunderstandings.",
                    ],
                    "summary": "Shared foundation identified: mutual desire for respectful clarity and constructive next steps.",
                }
                text = json.dumps(payload)
            else:
                text = json.dumps({"note": "structured local fallback", "possible_emotion": emotion, "confidence": conf})
        else:
            text = _compose_grounded_reply(mode, task, latest, emotion, alt_emotion, evidence, user_prompt)

        return LLMResult(
            text=text,
            provider=self.name,
            model=self.model,
            token_count=max(24, len(text.split()) * 2),
            latency_ms=max(12, int((time.monotonic() - start) * 1000)),
            is_fallback=True,
        )


def _extract_field(text: str, key: str) -> str:
    m = re.search(rf"{key}:\s*(.+?)(?:\n[A-Z_]+:|$)", text, re.DOTALL)
    return m.group(1).strip() if m else ""


def _analyze_signals(lower: str, raw: str) -> tuple[str, str, float, str]:
    if any(w in lower for w in ["frustrat", "argu", "never listen", "exhaust", "annoy", "unheard", "tired of"]):
        return "frustration", "disappointment or feeling unheard", 0.74, "expressions of repeated tension or feeling unheard"
    if any(w in lower for w in ["anxious", "worri", "scared", "overwhelm", "stress", "nervous"]):
        return "anxious concern", "feeling overwhelmed or uncertain", 0.72, "words signaling worry or pressure"
    if any(w in lower for w in ["sad", "hurt", "lonely", "heartbroken", "miss", "disappoint"]):
        return "hurt or sadness", "vulnerability or unmet emotional need", 0.70, "language reflecting emotional pain or distance"
    if any(w in lower for w in ["thank", "appreciat", "glad", "reliev", "agree", "makes sense", "hopeful"]):
        return "hopeful openness", "cautious optimism", 0.71, "constructive or appreciative phrasing"
    if "?" in raw:
        return "curiosity", "seeking reassurance or clarity", 0.64, "open question seeking perspective"
    return "thoughtful reflection", "quiet processing", 0.58, "the point you just raised"


def _infer_needs(lower: str) -> List[str]:
    needs = []
    if any(w in lower for w in ["hear", "listen", "understand", "explain"]):
        needs.append("to feel genuinely heard and understood")
    if any(w in lower for w in ["respect", "fair", "equal", "trust"]):
        needs.append("mutual respect and fairness")
    if any(w in lower for w in ["plan", "decide", "next", "agree", "compromise", "solution"]):
        needs.append("a clear, mutually agreed path forward")
    if not needs:
        needs.append("space for honest, calm reflection")
    return needs


def _extract_concerns(raw: str) -> List[str]:
    sentences = [s.strip() for s in re.split(r"[.!?\n]+", raw) if len(s.strip()) > 8]
    if not sentences:
        return ["desire for clearer mutual understanding"]
    return [s[:140] for s in sentences[:3]]


def _compose_grounded_reply(
    mode: str, task: str, latest: str, emotion: str, alt_emotion: str, evidence: str, full_prompt: str
) -> str:
    lower = re.sub(r'^["\'\s]+|["\'\s]+$', "", (latest or "").strip()).lower()
    words = lower.split()
    variant = sum(ord(ch) for ch in lower) % 3

    if len(words) <= 4 and any(
        re.search(rf"\b{re.escape(g)}\b", lower)
        for g in ("hi", "hii", "hello", "hey", "namaste", "namastey", "good morning", "good afternoon", "good evening")
    ):
        greetings = (
            "Namaste! I'm NIA. What's on your mind?",
            "Hey! I'm NIA — tell me what's going on today.",
            "Hi there, I'm NIA. Good to hear from you — what would you like to talk about?",
        )
        return greetings[variant]

    if "sanctuary" in task or mode == "reflect":
        if any(k in lower for k in ("secret", "private", "confidential", "trust")):
            return "Everything here stays private to you. Go at whatever pace feels right."
        if any(k in lower for k in ("bored", "interesting", "good mood", "energetic", "chat", "fun")):
            return "Sounds like a good vibe! Pick a topic — movies, tech, weekend plans, or anything random."
        if any(k in lower for k in ("pros and cons", "compare", "step by step", "options", "bullet")):
            return (
                "Here's a quick breakdown:\n"
                "1. What matters most right now?\n"
                "2. Real upside vs. downside of each option?\n"
                "3. What's one easy step you can test first?"
            )
        reflections = (
            f"Got it — let's take {evidence} one step at a time.",
            f"Sounds like there's a bit of {emotion} here. What part feels heaviest right now?",
            f"Makes sense to pause on that. Want the practical angle first, or just to vent a bit?",
        )
        return reflections[variant]

    if mode == "connect":
        if any(k in lower for k in ("no idea", "what to discuss", "what to share", "different topic", "no such", "nothing more", "not know")):
            return (
                "No pressure to pick a heavy topic—a light prompt works too. "
                "What's one small thing you're both looking forward to this week?"
            )
        if any(k in lower for k in ("how is", "how's", "day today", "not so good", "not so bad")):
            return (
                "Appreciate the honest check-in. On mixed days like that, "
                "what's one small highlight or breather you each noticed?"
            )
        snippet = latest.strip()[:90]
        return f"Picking up on \"{snippet}\"—what stands out to each of you about that right now?"

    if mode == "resolve":
        return (
            f"There looks to be some {emotion} mixed in ({evidence}), plus a shared goal of moving forward fairly. "
            "One helpful reset: each person names one concrete need that matters most before debating solutions."
        )

    # understand mode
    if any(k in lower for k in ("no idea", "what to discuss", "what to share", "different topic", "no such")):
        return (
            "Completely fine to keep it light. What's an everyday topic you'd both genuinely enjoy exploring right now?"
        )
    understand_variants = (
        f"There may be {emotion} here (or possibly {alt_emotion}). Pausing briefly so each side can state one core point clearly can keep this grounded.",
        f"Before jumping ahead, {evidence} suggests both intent and impact may be landing differently. Let's clarify the main takeaway each person hoped to share.",
        f"Feeling heard matters here—especially with {emotion} in the mix. Sharing one key need each without needing instant agreement can help reset.",
    )
    return understand_variants[variant]


def extract_json_object(text: str) -> Optional[Dict[str, Any]]:
    text = text.strip()
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        try:
            parsed = json.loads(match.group(0))
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            return None
    return None


class ProviderRouter:
    """Resolves configured LLM provider with transparent fallback and live health reporting."""

    def __init__(self):
        self.fallback = LocalStructuredProvider()
        self.last_error: str = ""

    def _configured_candidates(self) -> List[BaseLLMProvider]:
        s = get_settings()
        candidates: List[BaseLLMProvider] = []
        pref = s.LLM_PROVIDER.lower()

        def add_openai():
            if s.OPENAI_API_KEY:
                candidates.append(
                    OpenAICompatibleProvider(
                        s.OPENAI_API_KEY,
                        s.effective_openai_base_url,
                        s.effective_openai_model,
                        s.LLM_TIMEOUT_SECONDS,
                    )
                )

        def add_gemini():
            if s.GEMINI_API_KEY:
                candidates.append(GeminiProvider(s.GEMINI_API_KEY, s.GEMINI_MODEL, s.LLM_TIMEOUT_SECONDS))

        def add_anthropic():
            if s.ANTHROPIC_API_KEY:
                candidates.append(AnthropicProvider(s.ANTHROPIC_API_KEY, s.ANTHROPIC_MODEL, s.LLM_TIMEOUT_SECONDS))

        def add_ollama():
            candidates.append(OllamaProvider(s.OLLAMA_BASE_URL, s.OLLAMA_MODEL, s.LLM_TIMEOUT_SECONDS))

        if pref == "local_fallback":
            return [self.fallback]
        if pref == "openai":
            add_openai()
        elif pref == "gemini":
            add_gemini()
        elif pref == "anthropic":
            add_anthropic()
        elif pref == "ollama":
            add_ollama()
        else:  # auto
            add_openai()
            add_gemini()
            add_anthropic()
            add_ollama()

        return candidates

    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.4,
        json_mode: bool = False,
        force_provider: Optional[str] = None,
        max_tokens: Optional[int] = None,
        reasoning_effort: Optional[str] = None,
    ) -> LLMResult:
        if force_provider == "local_fallback":
            return await self.fallback.generate(
                system_prompt, user_prompt, temperature, json_mode, max_tokens, reasoning_effort
            )

        for provider in self._configured_candidates():
            if isinstance(provider, OllamaProvider):
                if not await provider.is_reachable():
                    continue
            try:
                res = await provider.generate(
                    system_prompt,
                    user_prompt,
                    temperature,
                    json_mode,
                    max_tokens=max_tokens,
                    reasoning_effort=reasoning_effort,
                )
                self.last_error = ""
                return res
            except Exception as exc:
                status_part = f"_{exc.response.status_code}" if isinstance(exc, httpx.HTTPStatusError) else ""
                err_label = f"{provider.name}{status_part}:{type(exc).__name__}"
                self.last_error = err_label
                logger.warning(
                    "LLM provider=%s model=%s failed (%s); trying next candidate/fallback.",
                    provider.name,
                    provider.model,
                    err_label,
                )
                continue

        return await self.fallback.generate(
            system_prompt, user_prompt, temperature, json_mode, max_tokens, reasoning_effort
        )

    def status_snapshot(self) -> Dict[str, Any]:
        """Lightweight, zero-network provider status snapshot safe for health checks and dashboards."""
        s = get_settings()
        pref = s.LLM_PROVIDER.lower()
        active = "local_fallback"
        model = self.fallback.model
        base_url = ""
        if pref != "local_fallback":
            if s.OPENAI_API_KEY and pref in ("auto", "openai"):
                active, model, base_url = "openai", s.effective_openai_model, s.effective_openai_base_url
            elif s.GEMINI_API_KEY and pref in ("auto", "gemini"):
                active, model = "gemini", s.GEMINI_MODEL
            elif s.ANTHROPIC_API_KEY and pref in ("auto", "anthropic"):
                active, model = "anthropic", s.ANTHROPIC_MODEL
            elif pref == "ollama" and s.OLLAMA_BASE_URL:
                active, model, base_url = "ollama", s.OLLAMA_MODEL, s.OLLAMA_BASE_URL

        return {
            "configured_mode": s.LLM_PROVIDER,
            "active_provider": active,
            "active_model": model,
            "active_base_url": base_url,
            "last_error": self.last_error,
            "ollama_reachable": False,
            "openai_configured": bool(s.OPENAI_API_KEY),
            "gemini_configured": bool(s.GEMINI_API_KEY),
            "anthropic_configured": bool(s.ANTHROPIC_API_KEY),
        }

    async def status(self) -> Dict[str, Any]:
        s = get_settings()
        ollama_up = False
        if s.LLM_PROVIDER.lower() in ("auto", "ollama"):
            ollama_up = await OllamaProvider(s.OLLAMA_BASE_URL, s.OLLAMA_MODEL).is_reachable()

        active = "local_fallback"
        model = self.fallback.model
        base_url = ""
        if s.LLM_PROVIDER.lower() != "local_fallback":
            if s.OPENAI_API_KEY and s.LLM_PROVIDER.lower() in ("auto", "openai"):
                active, model, base_url = "openai", s.effective_openai_model, s.effective_openai_base_url
            elif s.GEMINI_API_KEY and s.LLM_PROVIDER.lower() in ("auto", "gemini"):
                active, model = "gemini", s.GEMINI_MODEL
            elif s.ANTHROPIC_API_KEY and s.LLM_PROVIDER.lower() in ("auto", "anthropic"):
                active, model = "anthropic", s.ANTHROPIC_MODEL
            elif ollama_up:
                active, model = "ollama", s.OLLAMA_MODEL

        return {
            "configured_mode": s.LLM_PROVIDER,
            "active_provider": active,
            "active_model": model,
            "active_base_url": base_url,
            "last_error": self.last_error,
            "ollama_reachable": ollama_up,
            "openai_configured": bool(s.OPENAI_API_KEY),
            "gemini_configured": bool(s.GEMINI_API_KEY),
            "anthropic_configured": bool(s.ANTHROPIC_API_KEY),
        }


provider_router = ProviderRouter()
