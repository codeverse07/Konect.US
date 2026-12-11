# Konect.US — Human Connection, Reflection & AI-Facilitated Mediation

> *"Technology should not replace human connection. It should help people understand one another better."*

Konect.US is a full-stack, real-time web application powered by **AI Harmony** (LangGraph multi-agent orchestration) featuring:
- **User Accounts, Profiles & Granular Privacy Consents** (bcrypt + JWT revocation + email verification + password reset + account deletion)
- **Inner Sanctuary** — Private AI reflection space, emotional check-ins, journaling, and personal insights
- **The Bridge** — Two-person AI-facilitated mediation (`Connect`, `Understand`, `Resolve`) with strictly isolated private perspective spaces, explicit consent-based sharing, common-ground discovery, dual-confirmed agreements, and **deliberate AI silence**
- **Real-Time Messaging** — WebSocket live delivery, typing indicators, online presence, emoji reactions, edits/deletes, replies, and read receipts
- **Safety & Human Escalation** — Non-bypassable deterministic Stage 0 safety gate, room safety freeze, audit logging, and human support resources

## Quick Start

### Backend
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

### Frontend
```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` (API docs at `http://127.0.0.1:8000/docs`).

## Documentation
- [Technical Proposal & Architecture](docs/TECHNICAL_PROPOSAL.md)
- [Security, Privacy & Safety](docs/SECURITY_AND_PRIVACY.md)
- [Deployment & Testing Guide](docs/DEPLOYMENT_AND_TESTING.md)
- [Requirements Traceability Matrix](docs/REQUIREMENTS_TRACEABILITY.md)
