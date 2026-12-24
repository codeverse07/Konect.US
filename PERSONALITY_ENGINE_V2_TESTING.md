# Konect.US V2 — Local End-to-End Testing Guide

> **Production Protection Warning:** Your root `.env` currently points `DATABASE_URL` to PostgreSQL. Always set an **explicit isolated local SQLite URL** in your PowerShell session before running local migrations or backend tests so Neon production is never touched.

---

## 1. Automated Verification (Already Executed)

```powershell
# Backend full suite (regression + email + V2 personality + latency benchmark)
cd C:\Users\Sachin\Desktop\Konect.US\backend
.\.venv\Scripts\python.exe -m pytest -v -s

# Frontend TypeScript check + production build
cd C:\Users\Sachin\Desktop\Konect.US\frontend
npm run build
```

---

## 2. Start Isolated Local Backend & Frontend (PowerShell)

### Terminal 1 — Backend (Isolated SQLite DB + V2 Flags)
```powershell
cd C:\Users\Sachin\Desktop\Konect.US\backend

# Isolate completely from root .env PostgreSQL!
$env:APP_ENV="development"
$env:DATABASE_URL="sqlite:///./konect_v2_dev.db"
$env:LLM_PROVIDER="local_fallback"     # Or set your dev key when testing live LLM
$env:SMTP_HOST=""
$env:SEED_DEMO_DATA="true"
$env:HARMONY_COOLDOWN_SECONDS="0"
$env:HARMONY_MIN_MESSAGES_BETWEEN_INTERVENTIONS="1"

# Choose rollout mode (see Section 3 below):
$env:PERSONALITY_ENGINE_ENABLED="true"
$env:PERSONALITY_OBSERVATION_ONLY="false"
$env:PERSONALITY_PERSONALIZED_RESPONSES="true"
$env:PERSONALITY_ADAPTIVE_INTERVENTIONS="true"
$env:PERSONALITY_BEHAVIORAL_UPDATES_ENABLED="true"

# First-time SQLite migration setup (note pre-existing aab6d9ff5630 alter_column quirk on SQLite):
.\.venv\Scripts\alembic.exe upgrade 3aac7f0b80f5
.\.venv\Scripts\alembic.exe stamp aab6d9ff5630
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\alembic.exe current   # Expect: c7e4a9b12d01 (head)

# Start server
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

> **Note:** On PostgreSQL (e.g., a dedicated Neon dev branch), skip the `stamp` step and run `alembic upgrade head` directly.

### Terminal 2 — Frontend
```powershell
cd C:\Users\Sachin\Desktop\Konect.US\frontend
$env:VITE_API_URL="http://127.0.0.1:8000"
$env:VITE_WS_URL="ws://127.0.0.1:8000"
npm run dev
```

Open `http://localhost:5173`.

---

## 3. Toggling Feature Flags (Compare V1 vs. Release 1 / 2 / 3)

| Mode | PowerShell Env Flags | Expected Behavior |
|---|---|---|
| **V1 Disabled** | `PERSONALITY_ENGINE_ENABLED="false"` | Exact V1 behavior. `metadata_json.personality_mode == "disabled"`. |
| **Release 1 (Observation-Only)** | `ENGINE="true"`, `OBSERVATION_ONLY="true"` | Signals & profiles update privately after consent; AI replies unchanged (`applied_to_prompt: false`). |
| **Release 2 (Personalized)** | `ENGINE="true"`, `OBSERVATION_ONLY="false"`, `PERSONALIZED_RESPONSES="true"`, `ADAPTIVE_INTERVENTIONS="false"` | Tone, depth, structure adapt via `RESPONSE_STYLE_DIRECTIVES`; timing unchanged. |
| **Release 3 (Full Adaptive)** | All `true` except `OBSERVATION_ONLY="false"` | Style directives AND adaptive `PlanningAgent` intervention/mediation bias active. |

---

## 4. Manual End-to-End Test Walkthrough

### Synthetic Test Users (Seeded when `SEED_DEMO_DATA=true`)
- **User A (Maya Lin):** `maya@konect.us` / `MayaDemo123!` (open in regular browser window)
- **User B (Arjun Mehta):** `arjun@konect.us` / `ArjunDemo123!` (open in Incognito/private window)

### Test A — Assessment, Consent & Profile Transparency
1. Sign in as **Maya** → open **Settings** → click **Manage Personalization** (`/personality`).
2. Confirm the **non-clinical disclaimer** and active **Engine Mode** badge are visible.
3. Enable both opt-in consent toggles:
   - *Allow personalized responses*
   - *Allow gradual behavioural learning*
4. Go to **Optional Assessment (16 Qs)** → answer items leaning Reflective/Conceptual/Empathetic/Flexible → click **Save Preference Assessment**.
5. Verify **Overview & Preferences** shows continuous 0–100 bars, version incremented, and confidence score.
6. Go to **History & Observations** → verify `assessment` version entries appear.

### Test B — Evolving Conversation & Situational Adaptation (Sanctuary)
Send these 4 messages in Maya's Inner Sanctuary:
1. `"hello"` → Verify **no new behavioural observation** is added (greeting weight = 0).
2. `"I don't know whether I should leave my job."` → Expect confusion/clarification signal.
3. `"Everyone keeps telling me what to do. I'm tired of it!"` → Expect high frustration, low advice readiness, autonomy-supportive response (`offer_suggestion=False`).
4. `"Okay, let's compare the advantages and disadvantages step by step."` → Expect advice readiness jumps, structured options offered, **baseline profile unchanged**.
5. Click **Why Harmony spoke** beneath AI replies → verify safe adaptation note renders.

### Test C — User Override, Feedback & Reset Inferred
1. On `/personality` → **Learned Patterns**, drag **Directness** slider to `25` → click **Override & Lock**. Verify `Locked` badge appears.
2. Send `"Be brutally direct with me right now."` → verify `directness` stays locked at `25`!
3. Click **Off-base** feedback button on an AI reply (or test via `POST /api/harmony/feedback` with `"correction_note": "too long, please be concise"`).
4. Click **Reset Inferred** → verify observations clear while baseline assessment stays intact.

### Test D — Two-User Shared Bridge Isolation (Separate Browsers)
1. In **Window 2 (Incognito)**, sign in as **Arjun**, open `/personality`, grant consents, and set **Explicit Preferences** to `depth: concise`, `tone: direct_analytical`, `structure: structured`.
2. Verify privacy isolation via browser DevTools or curl: calling `GET /api/personality/profile?user_id=<maya_id>` with Arjun's token returns **403 Forbidden** and writes an `AuditLog` entry.
3. Open a shared **Bridge** room between Maya and Arjun. Trigger `@harmony`.
4. Confirm AI Harmony's reply balances empathy + structured practicality **without** mentioning any 4-letter type label, score, or assessment.
5. Open `/harmony` (**Harmony Telemetry**) → inspect `V2: adaptive` badge and confirm `llm_understanding_snapshot` is absent from API payloads.

### Test E — Consent Withdrawal & Rollback Verification
1. Uncheck both consent toggles on `/personality` for Arjun.
2. Send a detailed message (`"Please give me step by step bullet points"`).
3. Confirm **zero** new observations are recorded for Arjun.
4. Set `$env:PERSONALITY_ENGINE_ENABLED="false"` and restart backend → verify everything reverts cleanly to V1.

---

## 5. Rollback Local Test DB
```powershell
cd C:\Users\Sachin\Desktop\Konect.US\backend
$env:DATABASE_URL="sqlite:///./konect_v2_dev.db"
.\.venv\Scripts\alembic.exe downgrade -1    # Removes only the 4 V2 tables
# Or delete the isolated dev SQLite file entirely:
Remove-Item .\konect_v2_dev.db -ErrorAction SilentlyContinue
```

---

## 6. Pre-Push Checklist (Only After You Personally Approve & Test!)

1. Confirm all changes are reviewed: `git status` and `git diff main --stat`.
2. Confirm no secrets, `.db` files, or `.env` changes are staged.
3. Run `backend/.venv/Scripts/python.exe -m pytest -v` and `frontend: npm run build` one final time.
4. **Before deploying to Render/Neon:**
   - First **back up Neon PostgreSQL** (or create a Neon branch).
   - Keep `PERSONALITY_ENGINE_ENABLED=false` initially on Render.
   - Deploy `feat/personality-engine-v2` (Render runs `alembic upgrade head`, adding the 4 empty tables safely).
   - Roll out gradually:
     1. **Release 1:** `PERSONALITY_ENGINE_ENABLED=true`, `PERSONALITY_OBSERVATION_ONLY=true`
     2. **Release 2:** `PERSONALITY_OBSERVATION_ONLY=false`, `PERSONALITY_PERSONALIZED_RESPONSES=true`
     3. **Release 3:** `PERSONALITY_ADAPTIVE_INTERVENTIONS=true`
5. Monitor `/api/health`, Render logs, and `/api/harmony/telemetry/summary` at each stage.
