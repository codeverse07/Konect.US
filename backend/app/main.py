import asyncio
from contextlib import asynccontextmanager
import logging
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import admin, auth, bridge, harmony, messaging, notifications, personality, safety, sanctuary, users, webhooks, ws
from app.core.config import get_settings
from app.core.database import Base, SessionLocal, engine, is_sqlite, wait_for_db
from app.core.security import hash_password
from app.models.user import Profile, User, UserPreference
from app.seed import seed_demo_data

settings = get_settings()


def ensure_root_admin(db) -> None:
    if not settings.ROOT_ADMIN_EMAIL:
        return
    email = settings.ROOT_ADMIN_EMAIL.lower().strip()
    existing = db.query(User).filter(User.email == email).first()
    if existing:
        if not existing.is_admin or not existing.is_root_admin:
            existing.is_admin = True
            existing.is_root_admin = True
            existing.is_verified = True
            existing.onboarding_completed = True
            db.commit()
        return
    root = User(
        email=email,
        username=settings.ROOT_ADMIN_USERNAME.lower().strip(),
        password_hash=hash_password(settings.ROOT_ADMIN_INITIAL_PASSWORD),
        is_active=True,
        is_verified=True,
        is_admin=True,
        is_root_admin=True,
        onboarding_completed=True,
    )
    db.add(root)
    db.flush()
    db.add(Profile(user_id=root.id, display_name="Root Administrator"))
    db.add(UserPreference(user_id=root.id, theme="dark"))
    db.commit()


def _run_startup_db_tasks(log: logging.Logger) -> None:
    current_settings = get_settings()
    wait_for_db(engine)

    # In production and PostgreSQL environments, Alembic owns schema migrations exclusively.
    if not current_settings.is_production and is_sqlite:
        Base.metadata.create_all(bind=engine)
    else:
        log.info("Skipping Base.metadata.create_all(); schema is managed by Alembic.")

    db = SessionLocal()
    try:
        ensure_root_admin(db)
        auth.purge_expired_pending_registrations(db)
        if current_settings.SEED_DEMO_DATA:
            seed_demo_data(db)
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    email_cfg = get_settings().validate_email_configuration()
    log = logging.getLogger("konect.startup")
    log.info("Email configuration mode=%s sender=%s", email_cfg["mode"], email_cfg["sender"])
    for w in email_cfg["warnings"]:
        log.warning("Email configuration warning: %s", w)

    await asyncio.to_thread(_run_startup_db_tasks, log)
    yield


_FIELD_LABELS = {
    "email": "Email address",
    "email_or_username": "Email or username",
    "username": "Username",
    "display_name": "Display name",
    "name": "Name",
    "password": "Password",
    "new_password": "New password",
    "token": "Verification token",
    "confirmation_text": "Confirmation text",
    "title": "Title",
    "topic": "Topic",
    "mode": "Mode",
    "invitee_identifier": "Invitee email or username",
    "invitation_message": "Invitation note",
    "raw_narrative": "Perspective",
    "feelings_stated": "Feelings",
    "core_needs": "Core needs",
    "approved_summary": "Summary",
    "text": "Text",
    "description": "Description",
    "category": "Category",
    "severity": "Severity",
    "content": "Message",
    "emoji": "Reaction",
    "mood_label": "Mood",
    "mood_tag": "Mood",
    "intensity": "Intensity",
    "energy_level": "Energy level",
    "note": "Note",
    "prompt_used": "Prompt",
    "bio": "Bio",
    "avatar_url": "Avatar URL",
    "avatar_color": "Avatar color",
    "cultural_background": "Cultural background",
    "communication_style": "Communication style",
    "preferred_language": "Preferred language",
    "pronouns": "Pronouns",
    "timezone": "Timezone",
    "theme": "Theme",
    "ai_intervention_style": "AI pacing style",
    "data_retention_days": "Data retention days",
    "scope": "Consent setting",
    "answers": "Assessment answer",
    "dimension_key": "Preference dimension",
    "new_score": "Score",
    "reason": "Reason",
    "depth": "Explanation depth",
    "tone": "Preferred tone",
    "structure": "Structure",
    "reasoning": "Reasoning style",
    "corrected_emotion": "Feedback label",
    "correction_note": "Feedback note",
    "outcome_summary": "Outcome summary",
    "resolution_notes": "Resolution notes",
}


def _extract_field_key(loc) -> str:
    parts = [p for p in (loc or ()) if p not in ("body", "query", "path", "header")]
    if not parts:
        return ""
    if len(parts) >= 2 and str(parts[0]) == "answers":
        return "answers"
    return str(parts[-1])


def _format_single_validation_error(err: dict) -> str:
    err_type = str(err.get("type") or "")
    ctx = err.get("ctx") or {}
    raw_msg = str(err.get("msg") or "")
    field = _extract_field_key(err.get("loc"))
    label = _FIELD_LABELS.get(field) or (field.replace("_", " ").capitalize() if field else "Input")

    if err_type in ("json_invalid", "json_type"):
        return "Invalid request data. Please refresh and try again."

    if field == "confirmation_text" and err_type == "string_pattern_mismatch":
        return "Please type DELETE in all caps to confirm account deletion."

    if field == "username" and err_type == "string_pattern_mismatch":
        return "Username can only contain letters, numbers, dots (.), hyphens (-), and underscores (_)."

    if (field == "email" or "email" in raw_msg.lower()) and err_type in ("value_error", "string_pattern_mismatch"):
        return "Please enter a valid email address."

    if err_type == "string_too_short":
        min_len = ctx.get("min_length")
        if field == "token" and min_len is not None:
            return f"Please enter a valid token (at least {min_len} characters)."
        if field == "raw_narrative" and min_len is not None:
            return f"Please share a bit more about your perspective (at least {min_len} characters)."
        if field == "approved_summary" and min_len is not None:
            return f"Please write at least {min_len} characters for the summary you want to share."
        if field == "description" and min_len is not None:
            return f"Please provide a brief description (at least {min_len} characters)."
        if field == "text" and min_len is not None:
            return f"Please enter at least {min_len} characters."
        if field == "content":
            return "Message cannot be empty."
        if field == "display_name":
            return "Display name cannot be empty."
        if min_len == 1:
            return f"{label} is required."
        if min_len is not None:
            return f"{label} must be at least {min_len} characters."
        return f"{label} is too short."

    if err_type == "string_too_long":
        max_len = ctx.get("max_length")
        if max_len is not None:
            return f"{label} must be at most {max_len} characters."
        return f"{label} is too long."

    if err_type == "string_pattern_mismatch":
        if field in ("mode", "action", "status", "category", "severity", "theme", "ai_intervention_style", "scope", "depth", "tone", "structure", "reasoning"):
            return f"Please select a valid {label.lower()}."
        return f"{label} format is invalid."

    if err_type == "missing":
        return f"{label} is required."

    if err_type == "greater_than_equal" and ctx.get("ge") is not None:
        return f"{label} must be at least {ctx['ge']}."
    if err_type == "greater_than" and ctx.get("gt") is not None:
        return f"{label} must be greater than {ctx['gt']}."
    if err_type == "less_than_equal" and ctx.get("le") is not None:
        return f"{label} must be at most {ctx['le']}."
    if err_type == "less_than" and ctx.get("lt") is not None:
        return f"{label} must be less than {ctx['lt']}."

    if err_type in ("int_parsing", "int_type", "float_parsing", "float_type"):
        return f"{label} must be a valid number."
    if err_type in ("bool_parsing", "bool_type"):
        return f"{label} must be yes or no."
    if err_type in ("literal_error", "enum"):
        return f"Please select a valid {label.lower()}."
    if err_type == "too_short":
        return f"Please provide more details for {label.lower()}."
    if err_type == "too_long":
        return f"{label} has too many items."
    if err_type == "value_error":
        cleaned = raw_msg.removeprefix("Value error, ").strip()
        if cleaned and not any(ch in cleaned for ch in ("{", "}", "[", "]")):
            if not cleaned.endswith("."):
                cleaned += "."
            return cleaned[0].upper() + cleaned[1:]

    return f"Please check your {label.lower()} and try again."


def format_validation_errors(errors: list) -> str:
    messages: list[str] = []
    for err in errors:
        msg = _format_single_validation_error(err)
        if msg not in messages:
            messages.append(msg)
        if len(messages) >= 3:
            break
    return " ".join(messages) if messages else "Please check your input and try again."


app = FastAPI(
    title="Konect.US API",
    description="AI-Powered Human Connection, Inner Sanctuary, The Bridge Mediation & AI Harmony Engine",
    version="1.0.0",
    lifespan=lifespan,
)


@app.exception_handler(RequestValidationError)
async def request_validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={"detail": format_validation_errors(list(exc.errors()))},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logging.getLogger("konect.api").exception(
        "Unhandled error on %s %s: %s", request.method, request.url.path, type(exc).__name__
    )
    return JSONResponse(
        status_code=500,
        content={"detail": "Something went wrong on our side. Please try again."},
    )

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(users.router)
app.include_router(sanctuary.router)
app.include_router(bridge.router)
app.include_router(messaging.router)
app.include_router(notifications.router)
app.include_router(safety.router)
app.include_router(harmony.router)
app.include_router(personality.router)
app.include_router(webhooks.router)
app.include_router(ws.router)


@app.get("/api/health", tags=["Health"])
def health_check():
    from app.ai_harmony.personality.engine import get_feature_flags_snapshot
    from app.ai_harmony.providers import provider_router
    from app.core.database import engine

    current_settings = get_settings()
    llm_stat = provider_router.status_snapshot()
    p_flags = get_feature_flags_snapshot()
    return {
        "status": "ok",
        "app": current_settings.APP_NAME,
        "env": current_settings.APP_ENV,
        "database_dialect": engine.dialect.name,
        "demo_accounts_enabled": current_settings.SEED_DEMO_DATA,
        "llm_provider": current_settings.LLM_PROVIDER,
        "active_llm_provider": llm_stat["active_provider"],
        "active_llm_model": llm_stat["active_model"],
        "active_llm_base_url": llm_stat.get("active_base_url", ""),
        "last_llm_error": llm_stat.get("last_error", ""),
        "llm_configured": bool(
            llm_stat["openai_configured"] or llm_stat["gemini_configured"] or llm_stat["anthropic_configured"]
        ),
        "personality_engine_enabled": p_flags["personality_engine_enabled"],
        "personality_effective_mode": p_flags["effective_mode"],
        "personality_observation_only": p_flags["observation_only"],
    }


# Optional single-port SPA serving (serves built React app from frontend/dist when present)
FRONTEND_DIST_DIR = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if (FRONTEND_DIST_DIR / "index.html").is_file():
    assets_dir = FRONTEND_DIST_DIR / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        if full_path == "api" or full_path.startswith("api/") or full_path == "ws" or full_path.startswith("ws/"):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = (FRONTEND_DIST_DIR / full_path).resolve()
        if full_path and candidate.is_file() and FRONTEND_DIST_DIR.resolve() in candidate.parents:
            return FileResponse(str(candidate))
        return FileResponse(str(FRONTEND_DIST_DIR / "index.html"))
