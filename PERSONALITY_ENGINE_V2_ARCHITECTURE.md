# Konect.US V2 â€” Personality-Aware Continuous Orchestration Architecture

> **Branch:** `feat/personality-engine-v2` (branched cleanly from `main` @ `b558cba`)
> **Safety Default:** `PERSONALITY_ENGINE_ENABLED=false` (zero production behavior change until explicitly opted in)
> **Core Principle:** Non-clinical, opt-in, privacy-isolated, and zero extra blocking LLM calls on the real-time path.

---

## 1. Final V2 Architecture Diagram

```mermaid
flowchart TB
    In["User Message (POST /api/messaging/rooms/{id}/messages)"]

    subgraph Sync["SYNCHRONOUS REAL-TIME PATH (0 Extra LLM Calls)"]
        S0["Stage 0 â€” Deterministic Gate (gate.py)\nAuth, safety freeze, self-harm/abuse/injection, consent, cooldown"]
        S1["Stage 1 â€” Context Collector (context.py)\nLast 14 shared msgs, SharedApprovedInfo, forbidden_private_snippets"]
        S1B["Stage 1B â€” Personality Engine Real-Time (engine.py)\nâ€¢ Reads permitted profile + rolling ConversationState\nâ€¢ Separate read-only views per Bridge user (NEVER merged)\nâ€¢ Builds AdaptiveResponsePolicy + forbidden_personality_tokens"]
        S2["Stage 2/3 â€” Parallel ContextAgent (LLM JSON) + SafetyAgent (0 LLM)\nâ€¢ asyncio.gather() truly parallel!\nâ€¢ Refines policy w/ piggybacked cues\nâ€¢ CentralOrchestrator selective routing"]
        S4["Stage 4/5 â€” Specialists\nâ€¢ gather(ResearchAgent, PlanningAgent) [0 LLM]\nâ€¢ Adaptive bias nudge (only Release 3 flag ON)\nâ€¢ ReasoningAgent (optional LLM JSON)\nâ€¢ CommunicationAgent (injects sanitized style directives + clinical reminder)"]
        S6["Stage 6 â€” Validator (validator.py)\nâ€¢ Existing checks + NEW Personality Privacy Leak Guard\nâ€¢ Targeted retry: skips Research/Planning/Reasoning on retry!"]
        S7["Stage 7â€“9 â€” HarmonyDecision, AIIntervention.trace_json.personality, Dual WS Broadcast"]
    end

    subgraph Async["BACKGROUND LEARNING PATH (Post-Commit Â· Idempotent Â· Non-Blocking)"]
        BG["run_stage1b_background_learning()\nâ€¢ Checks flag + personality_behavioral_learning consent\nâ€¢ Updates rolling ConversationState (fast EMA Î±=0.55, decay=0.15)\nâ€¢ Inserts BehaviourObservation w/ UNIQUE(user_id, source_message_id, signal_key)\nâ€¢ Conservative EMA update: P_new = P_old + Î±Â·(E - P_old)\nâ€¢ Records PersonalityScoreHistory version row"]
    end

    In --> S0 -->|ALLOW| S1 --> S1B --> S2 --> S4 --> S6 --> S7
    S0 -->|non-ALLOW| FastExit["stage7_short_circuit (ESCALATE / WAIT / SILENCE)"] --> S7
    S6 -.->|"targeted retry (CommAgent only)"| S4
    S7 -.->|"after DB commit & WS emit\n(skips REJECT & ESCALATE)"| BG
    BG --> DB[(Neon PG / Local SQLite\n4 Additive Tables)]
    S1B --> DB
```

---

## 2. New Message Lifecycle

1. **Human Message Commit & Broadcast (Unchanged)**: `POST /api/messaging/rooms/{room_id}/messages` validates access, checks `!is_frozen_for_safety` (`423`) and `!terminated` (`409`), commits the user message & notifications FIRST, and broadcasts over WebSockets.
2. **Pre-Graph Stage 1 + Stage 1B Real-Time**: Inside `execute_harmony_pipeline()`, `collect_stage1_context()` loads strictly permitted shared context, then `run_stage1b_realtime()` runs in `<5 ms` (0 LLM calls) to read permitted profile(s) and `ConversationState`, compute initial `AdaptiveResponsePolicy`, and collect `forbidden_personality_tokens`. On any exception, it falls back cleanly to V1 (`fallback_used=True`).
3. **Stage 0 Gate (Unchanged Safety Priority)**: Runs deterministic auth, safety freeze, self-harm/coercion, prompt-injection, AI-consent, direct-room `@harmony`, cooldown, imbalance, and Jaccard repetition checks.
4. **Stage 2/3 (Now Truly Parallel)**: `ContextAgent` (1 LLM JSON call, now emitting optional piggybacked `behavioral_cues` & `situational_signals`) and `SafetyAgent` (0 LLM rules) execute concurrently via `asyncio.gather()`. Stage 1B policy is refined with the piggybacked cues at zero extra LLM cost.
5. **Stage 4/5 (Personalized & Targeted Retry)**: `PlanningAgent` receives `personality_policy` (applied only when `applied_to_intervention=True`, never overriding `ESCALATE`). `CommunicationAgent` receives the sanitized `RESPONSE_STYLE_DIRECTIVES` block (only when `applied_to_prompt=True`) and now consumes `clinical_disclaimer_needed`. On Stage 6 retry, `ResearchAgent`, `PlanningAgent`, and `ReasoningAgent` are reused instead of re-executed.
6. **Stage 6 Validation (Extended Leak Guard)**: In shared Bridge rooms, drafts are rejected if they echo private 4-letter type labels (e.g., `INFP`, `ESTJ`) or reference private personality assessments/inferred profiles.
7. **Stage 7â€“9 Persistence & Post-Response Background Learning**: Commits `AIIntervention` (with `trace_json.personality`), `AgentExecution`, `AgentMessage`, `Task`, and AI `Message` (with safe `personality_mode` & `personality_note`). Dual-emits over WS. **After** commit & broadcast, runs idempotent `run_stage1b_background_learning()` in its own `SessionLocal()` (skipped on `REJECT` and `ESCALATE`).

---

## 3. Three-Level Intelligence Model & EMA Scoring

| Level | Table / Field | Update Frequency | EMA Alpha (Î±) | Override Rule |
|---|---|---|---|---|
| **A. Baseline (Long-Term)** | `personality_profiles` (`dim_ei`, `dim_sn`, `dim_tf`, `dim_jp`, `declared_prefs_json`, `personal_values_json`) | Optional 16-Q assessment + explicit edits + rare confirmed self-report | `0.02` | Explicit declared prefs & assessment always win |
| **B. Behavioural (Medium-Term)** | `personality_profiles.behavioral_scores_json` (14 keys: 6 comm prefs + 8 DOCX traits) | Across repeated permitted messages | `0.10 Ã— conf Ã— weight` | User override locks key (`locked_by_user=True`) |
| **C. Situational (Real-Time)** | `conversation_states` (per `conversation_id`, `user_id`: anger, frustration, confusion, intensity, defensiveness, escalation, advice_readiness) | Every eligible message (decays toward neutral `0.15`; resets sharply on `"I was just joking"` corrections) | `0.55` (`0.90` on correction) | Never mutates permanent personality traits |

Formula (DOCX Section 7): `P_new = P_old + Î± Ã— (E - P_old)`. Greetings like `"hello"`, `"ok"`, `"thanks"` get `message_weight = 0.0` (ignored).

---

## 4. Complete List of Added Files

- `backend/app/models/personality.py` â€” 4 additive ORM models (`PersonalityProfile`, `BehaviourObservation`, `ConversationState`, `PersonalityScoreHistory`).
- `backend/alembic/versions/c7e4a9b12d01_add_personality_engine_v2_tables.py` â€” Additive migration + clean `downgrade()`.
- `backend/app/ai_harmony/personality/__init__.py`
- `backend/app/ai_harmony/personality/types.py`
- `backend/app/ai_harmony/personality/assessment.py` â€” Balanced 16-item non-clinical assessment (4 per dimension, reverse-keyed).
- `backend/app/ai_harmony/personality/scorer.py` â€” Pure EMA math, decay, greeting weights, sensitive-attribute blocklist.
- `backend/app/ai_harmony/personality/behavior_analyzer.py` â€” Deterministic linguistic + situational cue extractor.
- `backend/app/ai_harmony/personality/policy.py` â€” Single-user & neutral multi-user Bridge policy synthesizer.
- `backend/app/ai_harmony/personality/repository.py` â€” Strict ownership, idempotent observations, overrides, reset.
- `backend/app/ai_harmony/personality/engine.py` â€” `run_stage1b_realtime()` & `run_stage1b_background_learning()`.
- `backend/app/api/personality.py` â€” 8 non-admin, owner-scoped REST endpoints.
- `backend/tests/test_personality_v2.py` â€” 9 unit/integration/privacy/failure/perf tests.
- `frontend/src/pages/PersonalityPage.tsx` â€” Dedicated `/personality` UI (Overview, 16-Q Assessment, Learned Patterns, History & Observations).
- `PERSONALITY_ENGINE_V2_ARCHITECTURE.md` & `PERSONALITY_ENGINE_V2_TESTING.md`.

---

## 5. Complete List of Modified Files

- `backend/app/core/config.py` â€” Added 5 V2 feature flags + EMA tuning constants.
- `backend/app/schemas/user.py` â€” Extended `ConsentUpdateRequest.scope` regex with `personality_personalization` and `personality_behavioral_learning`.
- `backend/app/schemas/harmony.py` â€” Added optional defaulted `behavioral_cues`, `situational_signals`, `personality_mode`, `personality_note`.
- `backend/app/models/__init__.py` â€” Exported the 4 new models for Alembic.
- `backend/app/ai_harmony/agents.py` â€” Parallel-safe `SafetyAgent`, piggybacked JSON cues in `ContextAgent`, policy nudge in `PlanningAgent`, style block + `clinical_disclaimer_needed` in `CommunicationAgent`.
- `backend/app/ai_harmony/validator.py` â€” Added Stage 6 Personality Privacy Leak Guard.
- `backend/app/ai_harmony/graph.py` â€” Wired Stage 1B real-time bundle/policy, true `asyncio.gather()` in Stage 2, targeted retry skipping redundant agent calls, and `trace_json.personality`.
- `backend/app/ai_harmony/service.py` â€” Added optional `style_block` parameter for private coaching/journal reflections.
- `backend/app/api/messaging.py` â€” Attached safe `personality_mode`/`personality_note` to AI message metadata; invoked post-commit idempotent background learning.
- `backend/app/api/harmony.py` â€” Stripped internal `llm_understanding_snapshot` from REST `/interventions`; wired `/feedback` correction refinement hook.
- `backend/app/api/sanctuary.py` & `backend/app/api/bridge.py` â€” Optional read-only `style_block` for journal reflection & private perspective coaching.
- `backend/app/main.py` â€” Registered `personality.router`.
- `frontend/src/lib/types.ts`, `frontend/src/App.tsx`, `frontend/src/pages/SettingsPage.tsx`, `frontend/src/pages/OnboardingPage.tsx`, `frontend/src/components/chat/ChatWorkspace.tsx`, `frontend/src/pages/HarmonyTelemetryPage.tsx`.

---

## 6. Feature Flags (3-Release Gradual Rollout)

| Env Flag | Default | Release Role |
|---|---|---|
| `PERSONALITY_ENGINE_ENABLED` | `false` | Master switch. When `false`, exact V1 code path executes. |
| `PERSONALITY_OBSERVATION_ONLY` | `true` | **Release 1:** Collects signals/profiles privately; AI replies stay identical to V1. |
| `PERSONALITY_PERSONALIZED_RESPONSES` | `false` | **Release 2:** Set `OBSERVATION_ONLY=false` + this `true` to adapt tone/depth/structure. |
| `PERSONALITY_ADAPTIVE_INTERVENTIONS` | `false` | **Release 3:** Allows policy to nudge `PlanningAgent` timing/mediation focus. |
| `PERSONALITY_BEHAVIORAL_UPDATES_ENABLED` | `true` | Controls background EMA writes (still requires explicit user opt-in consent!). |

---

## 7. API Changes (`/api/personality/*` â€” Non-Admin JWT, Strictly Owner-Scoped)

| Method & Path | Purpose |
|---|---|
| `GET /api/personality/status` | Active feature flags + current user's consent state |
| `GET /api/personality/assessment/questions` | 16 balanced non-clinical items + scale + disclaimer |
| `POST /api/personality/assessment/submit` | Deterministic scoring (supports partial answers); saves versioned history |
| `GET /api/personality/profile` | Current user's baseline, declared prefs, inferred patterns & history (`?user_id=<other>` â†’ `403` + `AuditLog`) |
| `PATCH /api/personality/preferences` | Updates explicit declared preferences, values & decision tendencies |
| `POST /api/personality/inferred/override` | Corrects & locks (`locked_by_user=True`) a specific inferred dimension |
| `POST /api/personality/inferred/reset` | Clears inferred patterns/observations (`?include_baseline=true` also resets assessment) |
| `GET /api/personality/observations` | Transparent log of current user's permitted observations (no message text copies) |

---

## 8. Database Migration & Rollback

- **Revision:** `c7e4a9b12d01` (down_revision: `aab6d9ff5630`)
- **Type:** 100% additive â€” creates 4 new tables (`personality_profiles`, `behaviour_observations`, `conversation_states`, `personality_score_history`). Zero existing tables altered or dropped.
- **Verified Roundtrip:** Isolated SQLite `upgrade head` â†’ `c7e4a9b12d01`, `downgrade -1` â†’ `aab6d9ff5630`, `upgrade head` â†’ `c7e4a9b12d01`.
- **Pre-existing Migration Note:** Earlier revision `aab6d9ff5630` uses PostgreSQL-specific `op.alter_column(..., type_=Text())` without `batch_alter_table`, so a brand-new SQLite DB must `alembic upgrade 3aac7f0b80f5`, `alembic stamp aab6d9ff5630`, then `alembic upgrade head`. On PostgreSQL (Neon), `alembic upgrade head` runs straight through.

### Rollback Options
1. **Instant (no deploy):** Set `PERSONALITY_ENGINE_ENABLED=false` (or `PERSONALITY_OBSERVATION_ONLY=true`).
2. **Code:** Switch back to `main` (`git checkout main`) â€” all changes remain isolated on `feat/personality-engine-v2`.
3. **DB (only if desired):** `alembic downgrade -1` removes only the 4 new V2 tables; all original user/chat/bridge data stays untouched.

---

## 9. Verified Performance & Test Results

- **Pytest Full Suite:** **27 passed** (18 existing regression tests + 9 new V2 tests)
- **Benchmark (`local_fallback` harness, synchronous `async_ai=False`):**
  - V1 Disabled: **47 ms** (**2 LLM calls**)
  - V2 Adaptive: **62 ms** (**2 LLM calls** â€” **0 extra LLM calls**)
  - Delta: **+15 ms** local overhead (includes DB read + post-response observation commit)
- **Frontend Production Build:** `tsc -b && vite build` **PASSED** in `9.00s` (`dist/assets/index-Cnlu5H3F.js`, 494.33 kB).

---

## 10. Known Limitations & Remaining Risks

1. **In-Process Background Execution:** `run_stage1b_background_learning()` runs post-commit inside the same request/task process. On container restart during an in-flight `asyncio.create_task()`, that turn's observation may be skipped (never corrupting chat or creating duplicates thanks to `UNIQUE(user_id, source_message_id, signal_key)`).
2. **Deterministic Signal Extractor Precision:** Without an active cloud LLM returning `behavioral_cues`, pattern detection relies on curated linguistic cues. Real-world accuracy should be validated in **Release 1 (Observation-Only)** before enabling Release 2/3.
3. **Pre-existing Codebase Items Left Unchanged:** `.env` points to PostgreSQL; `safety.py` has placeholder India crisis resources; `ws_manager` and `RateLimiter` remain single-worker in-memory; `main.py` calls `create_all()` alongside Alembic.
4. **No Automated Browser Playwright Test Executed Here:** Frontend was verified via strict TypeScript + Vite production build (`npm run build`); interactive manual browser verification steps are detailed in `PERSONALITY_ENGINE_V2_TESTING.md`.
