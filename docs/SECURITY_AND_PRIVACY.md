# Konect.US — Security, Privacy & Safety Architecture

## 1. Core Privacy Principle: Architecture Over Prompts
Never rely on an LLM system prompt alone to protect private thoughts. Konect.US enforces privacy in the database schema, API authorization layer, Stage 1 Context Collector, and Stage 6 Output Validator.

## 2. Three-Space Data Isolation (`The Bridge`)
Every Bridge session maintains three strictly separated logical spaces:
1. **Participant A's Private Perspective (`private_perspectives` where `user_id == A`)**
2. **Participant B's Private Perspective (`private_perspectives` where `user_id == B`)**
3. **Shared Bridge Space (`shared_approved_info` + `conversations` + `messages`)**

### Enforced Controls
- **API Authorization (`backend/app/api/bridge.py`)**:
  - `GET /api/bridge/sessions/{id}/private` always queries by `user_id == current_user.id`. Passing `?user_id=<other>` triggers `403 Forbidden` and writes a `private_perspective_exfiltration_attempt` entry to `audit_logs`.
  - Room and Bridge endpoints verify active `RoomParticipant` / `creator_id` / `partner_id` membership; non-participants receive `403 Forbidden` and an `AuditLog` entry.
- **Stage 1 Context Isolation (`backend/app/ai_harmony/context.py`)**:
  - When running in the shared Bridge room, the LLM prompt builder reads ONLY `shared_approved_info`, `agreement_points`, and shared `messages`. It **never** injects `private_perspectives` into any LLM prompt.
- **Stage 6 Privacy Leak Detector (`backend/app/ai_harmony/validator.py`)**:
  - Cross-checks outgoing shared AI drafts against unconsented private snippets (`forbidden_private_snippets`). Any match causes Stage 6 to reject the draft and trigger retry or safe fallback.

## 3. Inner Sanctuary Isolation
- Inner Sanctuary rooms (`room_type='sanctuary'`), `emotional_checkins`, `journal_entries`, and `personal_insights` are strictly scoped to `owner_user_id == current_user.id`.

## 4. Authentication & Session Security
- Passwords hashed with `bcrypt` (12 salt rounds).
- Short-lived signed HS256 JWT tokens carrying `token_version`.
- `POST /api/auth/logout` and password resets increment `user.token_version`, immediately invalidating previously issued tokens.
- Email verification and password reset tokens are stored as SHA-256 hashes (`auth_tokens.token_hash`) with strict expiration and single-use `used_at` enforcement.
- In-memory sliding-window rate limiter protects auth endpoints.
- Permanent account deletion (`POST /api/auth/delete-account`) requires current password verification and explicit `"DELETE"` confirmation, cascading removal of user-owned private data.

## 5. Prompt Injection & AI Output Discipline
- Untrusted user text is wrapped in triple-quoted delimiters inside prompts (`_quote_untrusted`).
- Stage 0 Deterministic Gate catches common prompt-injection phrases attempting to extract private perspectives or system prompts and suppresses AI execution (`route="SUPPRESS"`).
- Stage 6 Output Validator blocks definitive motive attributions (`"you are definitely lying"`, `"your real motive is"`, clinical diagnoses) and triggers retry or a neutral fallback.

## 6. Safety Escalation & Non-Clinical Boundaries
- Stage 0 Deterministic Gate runs **before** any LLM call and immediately routes self-harm, threats, or coercion signals to `ESCALATE`, freezing the room (`is_frozen_for_safety=True`), creating a `SafetyReport`, logging an `AuditLog` record, and surfacing crisis resources (988, findahelpline.com, domestic abuse support, human mediator escalation).
- Ordinary AI agents cannot override a safety freeze (`423 Locked` on frozen rooms).
- AI Harmony explicitly reminds users it is not a licensed therapist or emergency responder.
