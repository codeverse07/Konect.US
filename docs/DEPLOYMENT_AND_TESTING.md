# Konect.US — Installation, Deployment & Testing Guide

## 1. Prerequisites
- Python 3.11+ (tested on Python 3.12.10)
- Node.js 20+ & npm (tested on Node v24.19.0)
- Optional for production: PostgreSQL 15+, Ollama (local LLM) or an OpenAI / Gemini / Anthropic API key

## 2. Local Development Setup

### Step 1: Environment Configuration
Copy `.env.example` to `.env` in the repository root (or `backend/.env`):
```powershell
Copy-Item .env.example .env
```
By default, Konect.US runs out-of-the-box using:
- `DATABASE_URL=sqlite:///./konect_us.db` (swap to `postgresql+psycopg://user:pass@localhost:5432/konect_us` for PostgreSQL)
- `LLM_PROVIDER=auto` (automatically uses `OPENAI_API_KEY`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, or running local Ollama at `http://localhost:11434`, and transparently falls back to `local_fallback` structured NLP if none are configured).

### Step 2: Backend Setup & Database Migrations
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```
API docs (Swagger/OpenAPI) are automatically served at `http://127.0.0.1:8000/docs`.

### Step 3: Frontend Setup
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173` in your browser.

## 3. Seeded Demo Accounts (Development Mode)
When `APP_ENV=development` and the database is empty, `app/seed.py` seeds three realistic accounts:
- **Maya Lin**: `maya@konect.us` / `MayaDemo123!`
- **Arjun Mehta**: `arjun@konect.us` / `ArjunDemo123!`
- **Elena Rossi**: `elena@konect.us` / `ElenaDemo123!`

These include an Inner Sanctuary session + check-in + journal for Maya, an active shared Bridge session between Maya & Arjun, and a pending Bridge invitation from Elena to Maya.

## 4. Automated Test Suite

### Backend E2E & Unit Suite (Pytest)
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```
Covers:
1. User registration, email verification, login, profile/preferences/consent persistence, token-revoking logout, password reset, account deletion.
2. Inner Sanctuary private AI reflection, emotional check-ins, journals, personal insights, session persistence.
3. Two-person Bridge full lifecycle (invite, accept, isolated private spaces, neutral reframe, explicit consent share, common ground, deliberate silence vs active intervention, dual-confirmed agreements).
4. AI failure recovery (Stage 6 validation rejection, retry loop, safe fallback, privacy leak guard).
5. Privacy & authorization isolation (`403 Forbidden` + `AuditLog` on cross-user private perspective & room access).
6. Safety escalation (Stage 0 deterministic gate escalation, room safety freeze, `423 Locked`, support resources).
7. Real-time WebSocket message broadcast, reactions, edits, deletes, and read receipts.

### Frontend Production Build Check
```powershell
cd frontend
npm run build
```

## 5. Production Deployment (Docker Compose)
A `docker-compose.yml` is included at the repository root to run PostgreSQL 16 + FastAPI Backend + Nginx-served Frontend SPA.
1. Set a strong `SECRET_KEY`, `DATABASE_URL`, and your LLM API key in `.env`.
2. Run `docker compose up --build -d`.
3. Run migrations inside the backend container: `docker compose exec backend alembic upgrade head`.
