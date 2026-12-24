from contextlib import asynccontextmanager
import logging
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api import admin, auth, bridge, harmony, messaging, notifications, personality, safety, sanctuary, users, webhooks, ws
from app.core.config import get_settings
from app.core.database import Base, SessionLocal, engine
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


@asynccontextmanager
async def lifespan(app: FastAPI):
    email_cfg = get_settings().validate_email_configuration()
    log = logging.getLogger("konect.startup")
    log.info("Email configuration mode=%s sender=%s", email_cfg["mode"], email_cfg["sender"])
    for w in email_cfg["warnings"]:
        log.warning("Email configuration warning: %s", w)

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        ensure_root_admin(db)
        if settings.SEED_DEMO_DATA:
            seed_demo_data(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="Konect.US API",
    description="AI-Powered Human Connection, Inner Sanctuary, The Bridge Mediation & AI Harmony Engine",
    version="1.0.0",
    lifespan=lifespan,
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
async def health_check():
    from app.ai_harmony.personality.engine import get_feature_flags_snapshot
    from app.ai_harmony.providers import provider_router
    from app.core.database import engine

    llm_stat = await provider_router.status()
    p_flags = get_feature_flags_snapshot()
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "env": settings.APP_ENV,
        "database_dialect": engine.dialect.name,
        "demo_accounts_enabled": settings.SEED_DEMO_DATA,
        "llm_provider": settings.LLM_PROVIDER,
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
