# Konect.US — Technical Implementation Proposal & Architecture Blueprint

> *"Technology should not replace human connection. It should help people understand one another better."*

---

## 1. Executive Summary & Central Problem

### Central Problem
From `KONECT_US_Proposal.docx`:
> People struggle to understand themselves, to understand each other, and to resolve disagreements fairly.

Traditional digital communication tools amplify misunderstandings (fast, unmediated text lacks tone and nuance), while conventional AI chatbots reply to every prompt and side with whoever spoke last. **Konect.US** solves this with one context-aware, privacy-isolated multi-agent system (**AI Harmony**) spanning three interconnected experiences:

1. **Inner Sanctuary** — Private personal reflection, emotional check-ins, journaling, and empathetic AI companionship.
2. **The Bridge** — Structured two-person AI-facilitated mediation with strictly isolated private perspective spaces, explicit consent-based sharing, common-ground discovery, and real-time facilitation.
3. **Real-Time Human Messaging & Escalation** — Persistent 1:1 conversations and controlled safety escalation to human support when a situation exceeds AI boundaries.

### Guiding Design Principles
1. **Understand the person, not merely the sentence.**
2. **Understand the interaction, not merely the two participants separately.**
3. **Deliberate silence is a first-class AI decision.** Unlike a typical chatbot that replies to every message, AI Harmony observes each message and selects the least intrusive useful intervention—often choosing **SILENCE**.
4. **Interpretations are estimates, not verdicts.** Every emotional/intent reading carries evidence, confidence, and an alternative interpretation, and invites user correction.
5. **Privacy is architecture, not a prompt.** Private memories and perspectives are isolated in separate database tables and enforced via backend authorization—never exposed to shared rooms or another participant without explicit owner consent.

---

## 2. Requirements-to-Implementation Mapping

| Proposal / Prompt Requirement | Implementation Module | Key Entities & Endpoints | Verification Strategy |
|---|---|---|---|
| **Three Conversation Modes (`Connect`, `Understand`, `Resolve`)** | `ai_harmony/agents.py`, `bridge.py` | `BridgeSession.mode`, mode-conditioned orchestrator routing | Unit & integration tests per mode |
| **AI as Intelligent Third Participant (Speak vs. Silence)** | `ai_harmony/gate.py`, `ai_harmony/graph.py` | `AIIntervention.decision_type` (`RESPOND`, `SUGGEST`, `SILENCE`, `WAIT`, `ESCALATE`) | Deterministic gate tests + multi-turn Bridge tests |
| **Uncertainty-Aware Emotion & Intent Analysis** | `schemas/harmony.py`, `ai_harmony/agents.py` | `possible_emotion`, `confidence`, `evidence`, `alternative_interpretation`, `recommended_action` | Pydantic validation + user correction API tests |
| **User Authentication, Profiles, Preferences & Deletion** | `api/auth.py`, `api/users.py`, `core/security.py` | `User`, `Profile`, `UserPreference`, `ConsentRecord` | Auth lifecycle, password hash, JWT, deletion & audit tests |
| **Inner Sanctuary (Private AI Space, Journal, Check-Ins)** | `api/sanctuary.py`, `pages/SanctuaryPage.tsx` | `Conversation(kind='sanctuary')`, `EmotionalCheckIn`, `JournalEntry`, `PersonalInsight` | Privacy isolation tests + AI response persistence tests |
| **The Bridge (13-Step Mediation Workflow)** | `api/bridge.py`, `pages/BridgePage.tsx` | `BridgeSession`, `Invitation`, `PrivatePerspective`, `SharedApprovedInfo`, `AgreementPoint` | End-to-end 2-user Bridge workflow & consent gate tests |
| **Strict 3-Space Privacy Isolation (A Private, B Private, Shared)** | `api/deps.py`, `ai_harmony/context.py` | Row-level owner checks on `PrivatePerspective`; context collector filters by `SharedApprovedInfo` | Cross-user unauthorized access tests (403 + AuditLog) |
| **AI Harmony Stages 0–9 (LangGraph + Specialized Agents)** | `ai_harmony/` package | `AgentExecution`, `AgentMessage`, `Task`, `Feedback` | Stage 0 gate tests, orchestrator selective routing, Stage 6 recovery/fallback tests |
| **Real-Time Messaging (WS, Typing, Presence, Reactions, Threads)** | `api/ws.py`, `api/messaging.py`, `core/websocket.py` | `Room`, `RoomParticipant`, `Message`, `MessageReaction`, `Notification` | WebSocket real-time delivery, edit/delete, reaction & read-receipt tests |
| **Human Escalation & Safety Controls** | `api/safety.py`, `ai_harmony/gate.py`, `SafetyAgent` | `SafetyReport`, `AuditLog`, safety freeze on `BridgeSession` | Safety keyword/coercion gate tests + non-bypassable escalation tests |

---

## 3. System Architecture Diagram

```mermaid
flowchart TB
    subgraph Client["Frontend (React + Vite + TypeScript + Tailwind + Framer Motion)"]
        UI_Nav["Left Panel: Profile, Sanctuary, Bridge, DMs, Invites, Settings"]
        UI_Center["Central Area: Real-Time Chat, AI Cards, Private Space, Journal"]
        UI_Right["Right Panel: Participants, Common Ground, Progress, Harmony Inspector"]
        WS_Client["WebSocket Client + REST Client"]
    end

    subgraph Backend["Backend (FastAPI + Pydantic + SQLAlchemy)"]
        Auth["Auth & RBAC Layer (JWT, Argon2/PBKDF2, Rate Limiter, AuditLog)"]
        API_Rest["REST APIs: Auth, Users, Sanctuary, Bridge, Messaging, Safety, Harmony"]
        WS_Hub["WebSocket Hub: Rooms, Presence, Typing, Read Receipts, Live Interventions"]
        DB_Guard["Strict Privacy Boundary: PrivatePerspective vs SharedApprovedInfo"]
    end

    subgraph Harmony["AI Harmony Multi-Agent Engine (LangGraph)"]
        S0["Stage 0: Deterministic Gate (No LLM) -> ALLOW / SUPPRESS / HOLD / REJECT / ESCALATE"]
        S1["Stage 1: Strict Context Collector (Private vs Consented Shared)"]
        S2["Stage 2: Intent & Situation Understanding"]
        S3["Stage 3: Central Orchestrator (Selective Routing & Budgets)"]
        S4["Stage 4: Specialized Agents (Context, Research, Reasoning, Planning, Communication, Safety)"]
        S5["Stage 5: Agent Message Bus & Shared State"]
        S6["Stage 6: Validator (Pydantic, Privacy Leak, Fairness, Retry/Fallback)"]
        S7["Stage 7-9: Decision Control (Speak/Silence/Escalate), Output & Feedback Memory"]
        LLM["LLM Provider Abstraction (Ollama | OpenAI-Compatible | Gemini | Anthropic | LocalFallback)"]
    end

    subgraph Storage["Persistence Layer"]
        DB["PostgreSQL (Prod) / SQLite (Local Dev) + Alembic Migrations"]
    end

    Client <-->|HTTPS + WSS| Backend
    API_Rest --> Auth --> DB_Guard --> Storage
    WS_Hub --> Auth
    API_Rest --> Harmony
    WS_Hub --> Harmony
    S0 --> S1 --> S2 --> S3 --> S4 <--> S5 --> S6 --> S7
    S4 --> LLM
    S7 --> Storage
```

---

## 4. Database Entity-Relationship (ER) Diagram

```mermaid
erDiagram
    USERS ||--|| PROFILES : has
    USERS ||--|| USER_PREFERENCES : configures
    USERS ||--o{ CONSENT_RECORDS : grants
    USERS ||--o{ NOTIFICATIONS : receives
    USERS ||--o{ AUDIT_LOGS : triggers
    USERS ||--o{ SAFETY_REPORTS : files
    USERS ||--o{ FEEDBACK : submits

    USERS ||--o{ ROOM_PARTICIPANTS : joins
    ROOMS ||--o{ ROOM_PARTICIPANTS : contains
    ROOMS ||--o{ CONVERSATIONS : scopes
    CONVERSATIONS ||--o{ MESSAGES : holds
    MESSAGES ||--o{ MESSAGE_REACTIONS : receives
    MESSAGES ||--o{ MESSAGES : replies_to

    USERS ||--o{ EMOTIONAL_CHECKINS : logs
    USERS ||--o{ JOURNAL_ENTRIES : writes
    USERS ||--o{ PERSONAL_INSIGHTS : receives

    BRIDGE_SESSIONS ||--|| ROOMS : owns_shared_room
    BRIDGE_SESSIONS ||--o{ INVITATIONS : sends
    BRIDGE_SESSIONS ||--o{ PRIVATE_PERSPECTIVES : isolates
    BRIDGE_SESSIONS ||--o{ SHARED_APPROVED_INFO : publishes
    BRIDGE_SESSIONS ||--o{ AGREEMENT_POINTS : tracks

    ROOMS ||--o{ AI_INTERVENTIONS : records
    AI_INTERVENTIONS ||--o{ AGENT_EXECUTIONS : spawns
    AI_INTERVENTIONS ||--o{ AGENT_MESSAGES : logs
    AI_INTERVENTIONS ||--o{ TASKS : decomposes
```

### Security & Isolation Boundaries in the Data Layer
1. **`PrivatePerspective`** is keyed by `(bridge_session_id, user_id)` and NEVER returned to any user whose `id != user_id`. Even AI Harmony's shared-room context collector is forbidden from querying `PrivatePerspective`.
2. **`SharedApprovedInfo`** is created ONLY when a user explicitly submits/approves content from their private perspective (or edits the AI's neutral reframing and clicks *Approve & Share*).
3. **`Conversation(kind='sanctuary')`** is strictly owned by `owner_user_id` and rejects all access from other users with `403 Forbidden` + an `AuditLog` entry.
4. **Prompt Injection & Output Leak Guard**: Stage 6 `OutputValidator` checks every outgoing shared AI intervention to ensure it does not echo private-only strings or raw internal reasoning, and treats all user messages as untrusted data wrapped in delimited quotes inside prompts.

---

## 5. Core User Journeys

### Journey 1: New User Onboarding & Inner Sanctuary
```mermaid
flowchart LR
    A["Register Account"] --> B["Verify Email Token"]
    B --> C["Complete Profile & Avatar"]
    C --> D["Set Privacy & AI Consents"]
    D --> E["Dashboard Home"]
    E --> F["Inner Sanctuary: Check-in / Journal / Private AI Chat"]
    F --> G["AI Harmony Reflects + Saves Insight"]
```

### Journey 2: The Bridge Two-Person Mediation
```mermaid
flowchart LR
    U1["User A Creates Bridge (Mode: Connect/Understand/Resolve)"] --> U2["Invites User B"]
    U2 --> U3{"User B Accepts?"}
    U3 -->|Decline| D["Session Declined / Closed"]
    U3 -->|Accept| P["Isolated Private Spaces (A Private | B Private)"]
    P --> P2["Each Explains Perspective + AI Neutral Reframing"]
    P2 --> C["Explicit Consent Gate: Approve What to Share"]
    C --> S["Shared Bridge Room + Common Ground Discovery"]
    S --> M["Real-Time 3-Participant Chat (Speak vs Deliberate Silence)"]
    M --> E{"Outcome"}
    E -->|Mutual Confirmation| R1["Agreed Points Recorded & Concluded"]
    E -->|Unresolved| R2["Paused or Marked Unresolved"]
    E -->|Safety Flag| R3["Safety Escalation + Human Support"]
```

---

## 6. Technology Stack Justification

| Layer | Choice | Justification |
|---|---|---|
| **Frontend** | React 18 + Vite + TypeScript | Fast builds, strict type safety for complex state (Bridge stages, WS events, AI Harmony schemas), clean SPA architecture. |
| **Styling & Motion** | Tailwind CSS + Lucide + Framer Motion | Cohesive light/dark theme tokens, crisp iconography, smooth message & typing animations without heavy UI bloat. |
| **Backend** | FastAPI + Pydantic v2 + Uvicorn | Native async for WebSockets + parallel LLM agent calls, automatic OpenAPI docs (`/docs`), strict Pydantic validation. |
| **AI Orchestration** | LangGraph + LangChain Core | Explicit state machine for Stages 0–9, conditional routing, retry loops, and structured Pydantic outputs. |
| **LLM Provider Layer** | Custom Async Provider Abstraction | Supports Ollama, OpenAI-compatible, Gemini, Anthropic, and deterministic local fallback via `.env` with zero code changes. |
| **Database & ORM** | SQLAlchemy 2.0 + Alembic (PostgreSQL / SQLite) | Full relational integrity and migrations for PostgreSQL in production; zero-setup SQLite fallback for local testing/demo. |
| **Testing** | Pytest + FastAPI TestClient + Playwright | Real API/WebSocket/privacy/AI-failure tests in Pytest plus end-to-end browser verification in Playwright. |

---

## 7. Key Assumptions & Ambiguities Resolved

1. **Database Engine for Local Demonstration vs. Production**: PostgreSQL is the target production database (configured via `DATABASE_URL`). Because local developer/demo environments may not have a running PostgreSQL server, SQLAlchemy and Alembic are configured to support both PostgreSQL (`postgresql+psycopg://...`) and SQLite (`sqlite:///./konect.db`) seamlessly without schema divergence.
2. **LLM Provider Availability**: The system ships with a configurable provider layer (`LLM_PROVIDER=ollama|openai|gemini|anthropic|local_fallback`). If an external API key or local Ollama instance is configured, real LLM calls power Stages 2–6; if none is configured or an upstream LLM fails, Stage 6 transparently falls back to a rule-and-NLP-grounded local structured facilitator (`mode="local_fallback"`) and surfaces the active engine honestly in UI telemetry and logs.
3. **Email Verification & Password Reset in Self-Contained MVP**: Without an external SMTP server configured, verification and reset tokens are persisted securely (hashed/expiring tokens in DB), delivered via an abstract mailer (SMTP if configured, otherwise logged & surfaced cleanly in a development/demo verification banner so stakeholders can test the complete flow end-to-end).
4. **Redis Exclusion**: Per MVP guidance ("Use Redis only if a demonstrated requirement justifies it"), real-time WebSocket pub/sub, presence, and cooldown tracking run cleanly in-process via async connection state + persisted DB timestamps, keeping the MVP simple and single-process deployable while maintaining a clean interface for future Redis pub/sub scaling.
