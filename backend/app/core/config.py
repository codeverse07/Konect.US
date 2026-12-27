from functools import lru_cache
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Konect.US"
    APP_ENV: str = "development"
    DEBUG: bool = True
    SEED_DEMO_DATA: bool = False

    DATABASE_URL: str = "sqlite:///./konect_us.db"
    DB_CONNECT_TIMEOUT_SECONDS: int = 10
    DB_STARTUP_MAX_RETRIES: int = 5
    DB_STARTUP_RETRY_DELAY_SECONDS: float = 2.0
    # Disable psycopg3 prepared statements by default so pooled PostgreSQL (e.g. Neon PgBouncer) never hits DuplicatePreparedStatement
    DB_DISABLE_PREPARED_STATEMENTS: bool = True

    SECRET_KEY: str = "dev-change-me-to-a-long-random-secret-key-at-least-32-chars"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 120
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    ALGORITHM: str = "HS256"

    FRONTEND_URL: str = "http://localhost:5173"
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    # LLM Provider settings
    LLM_PROVIDER: str = "auto"  # auto | ollama | openai | gemini | anthropic | local_fallback
    LLM_TIMEOUT_SECONDS: int = 20
    LLM_MAX_RETRIES: int = 2

    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "llama3.1:8b"

    OPENAI_API_KEY: str = ""
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"
    OPENAI_MODEL: str = "gpt-4o-mini"

    @property
    def effective_openai_base_url(self) -> str:
        base = (self.OPENAI_BASE_URL or "https://api.openai.com/v1").strip().rstrip("/")
        if self.OPENAI_API_KEY.strip().startswith("gsk_") and base == "https://api.openai.com/v1":
            return "https://api.groq.com/openai/v1"
        return base

    @property
    def effective_openai_model(self) -> str:
        model = (self.OPENAI_MODEL or "gpt-4o-mini").strip()
        if self.OPENAI_API_KEY.strip().startswith("gsk_") and model == "gpt-4o-mini":
            return "openai/gpt-oss-20b"
        return model

    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"

    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = "claude-3-5-haiku-latest"

    # AI Harmony deterministic policy defaults
    HARMONY_COOLDOWN_SECONDS: int = 45
    HARMONY_MIN_MESSAGES_BETWEEN_INTERVENTIONS: int = 3
    HARMONY_CONFIDENCE_THRESHOLD: float = 0.65

    # Konect.US V2 — Stage 1B Continuous Personality Orchestration Feature Flags
    # Safe production defaults: engine disabled until explicitly opted in.
    PERSONALITY_ENGINE_ENABLED: bool = False
    PERSONALITY_OBSERVATION_ONLY: bool = True
    PERSONALITY_PERSONALIZED_RESPONSES: bool = False
    PERSONALITY_ADAPTIVE_INTERVENTIONS: bool = False
    PERSONALITY_BEHAVIORAL_UPDATES_ENABLED: bool = True

    # Conservative EMA update tuning (P_new = P_old + alpha * (E - P_old))
    PERSONALITY_EMA_ALPHA_BASELINE: float = 0.02
    PERSONALITY_EMA_ALPHA_BEHAVIORAL: float = 0.10
    PERSONALITY_EMA_ALPHA_SITUATIONAL: float = 0.55
    PERSONALITY_SITUATIONAL_DECAY: float = 0.15
    PERSONALITY_MIN_EVIDENCE_FOR_PERSONALIZATION: int = 2
    PERSONALITY_CONFIDENCE_FLOOR: float = 0.45

    # Root Admin bootstrap (cannot self-register as admin via public signup)
    ROOT_ADMIN_EMAIL: str = "letsspill.in@gmail.com"
    ROOT_ADMIN_USERNAME: str = "root_admin"
    ROOT_ADMIN_INITIAL_PASSWORD: str = "KonectRoot#2026!"
    ADMIN_EMAILS: str = ""

    # Rate limit & anti-abuse defaults (override via env for tuning)
    RATE_LIMIT_REQUESTS_PER_MINUTE: int = 120
    TRUST_PROXY_HEADERS: bool = False
    PENDING_REGISTRATION_EXPIRE_HOURS: int = 24

    AUTH_REGISTER_IP_LIMIT: int = 5
    AUTH_REGISTER_ID_LIMIT: int = 3
    AUTH_REGISTER_WINDOW_SECONDS: int = 3600

    AUTH_LOGIN_IP_LIMIT: int = 10
    AUTH_LOGIN_WINDOW_SECONDS: int = 300
    AUTH_LOGIN_ID_MAX_FAILURES: int = 5
    AUTH_LOGIN_LOCKOUT_SECONDS: int = 900

    AUTH_PASSWORD_IP_LIMIT: int = 5
    AUTH_PASSWORD_ID_LIMIT: int = 3
    AUTH_PASSWORD_WINDOW_SECONDS: int = 900

    AUTH_VERIFY_IP_LIMIT: int = 10
    AUTH_VERIFY_WINDOW_SECONDS: int = 900

    # Transactional Email Delivery (auto | resend | brevo_api | smtp)
    EMAIL_PROVIDER: str = "auto"
    RESEND_API_KEY: str = ""
    RESEND_WEBHOOK_SECRET: str = ""
    BREVO_API_KEY: str = ""
    EMAIL_FROM_NAME: str = "Konect.US"
    EMAIL_FROM_ADDRESS: str = ""
    EMAIL_REPLY_TO: str = ""
    EMAIL_TIMEOUT_SECONDS: int = 15
    EMAIL_MAX_RETRIES: int = 2
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = "noreply@konect.us"

    @property
    def is_production(self) -> bool:
        return self.APP_ENV.lower().strip() == "production"

    @property
    def active_email_provider(self) -> str:
        forced = (self.EMAIL_PROVIDER or "auto").lower().strip()
        if forced in ("resend", "brevo_api", "smtp"):
            return forced
        if self.RESEND_API_KEY.strip():
            return "resend"
        if self.BREVO_API_KEY.strip():
            return "brevo_api"
        if self.SMTP_HOST.strip():
            return "smtp"
        return "none"

    @property
    def effective_sender_email(self) -> str:
        if self.EMAIL_FROM_ADDRESS.strip():
            return self.EMAIL_FROM_ADDRESS.strip()
        smtp_from = self.SMTP_FROM.strip()
        if self.is_production and self.active_email_provider == "resend":
            # Ensure Resend production never accidentally sends with a free webmail address
            free_domains = ("@gmail.com", "@yahoo.com", "@outlook.com", "@hotmail.com")
            if smtp_from and not smtp_from.lower().endswith(free_domains):
                return smtp_from
            return "noreply@konect.us"
        return smtp_from or self.SMTP_USER.strip() or "noreply@konect.us"

    @property
    def effective_reply_to(self) -> str:
        return self.EMAIL_REPLY_TO.strip() or self.effective_sender_email

    def validate_email_configuration(self) -> dict:
        warnings: List[str] = []
        active = self.active_email_provider
        sender = self.effective_sender_email
        sender_domain = sender.split("@")[-1].lower() if "@" in sender else ""
        has_resend = bool(self.RESEND_API_KEY.strip())
        has_brevo_api = bool(self.BREVO_API_KEY.strip())
        has_smtp = bool(self.SMTP_HOST.strip())
        has_webhook_secret = bool(self.RESEND_WEBHOOK_SECRET.strip())

        if self.is_production:
            if active == "resend":
                mode = "production_resend" if has_resend else "unconfigured"
                if not has_resend:
                    warnings.append("EMAIL_PROVIDER=resend but RESEND_API_KEY is missing.")
                if sender_domain != "konect.us":
                    warnings.append(f"Sender domain '{sender_domain}' does not match verified konect.us domain.")
                if not has_webhook_secret:
                    warnings.append("RESEND_WEBHOOK_SECRET is not set; Resend delivery/bounce webhook verification is disabled.")
            elif active == "brevo_api":
                mode = "production_brevo_api" if has_brevo_api else "unconfigured"
                if not has_brevo_api:
                    warnings.append("EMAIL_PROVIDER=brevo_api but BREVO_API_KEY is missing.")
            elif active == "smtp":
                mode = "production_smtp" if has_smtp else "unconfigured"
                if not has_smtp:
                    warnings.append("EMAIL_PROVIDER=smtp but SMTP_HOST is missing.")
                elif self.SMTP_PORT in (25, 465, 587):
                    warnings.append(
                        f"SMTP_PORT={self.SMTP_PORT} may be blocked on Render; use port 2525 (Brevo) or HTTPS API (BREVO_API_KEY / RESEND_API_KEY)."
                    )
            else:
                mode = "unconfigured"
                warnings.append("No email provider configured in production (set RESEND_API_KEY, BREVO_API_KEY, or SMTP_HOST).")

            if "localhost" in self.FRONTEND_URL or "127.0.0.1" in self.FRONTEND_URL:
                warnings.append("FRONTEND_URL still points to localhost in production.")
        else:
            mode = (
                "development_resend"
                if active == "resend"
                else (
                    "development_brevo_api"
                    if active == "brevo_api"
                    else ("development_smtp" if active == "smtp" else "development_preview")
                )
            )

        return {
            "mode": mode,
            "active_provider": active,
            "is_production": self.is_production,
            "resend_configured": has_resend,
            "brevo_api_configured": has_brevo_api,
            "smtp_configured": has_smtp,
            "smtp_port": self.SMTP_PORT if has_smtp else None,
            "webhook_secret_configured": has_webhook_secret,
            "sender": f"{self.EMAIL_FROM_NAME} <{sender}>",
            "reply_to": self.effective_reply_to,
            "frontend_url": self.FRONTEND_URL.rstrip("/"),
            "warnings": warnings,
        }

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip().rstrip("/") for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def admin_email_list(self) -> List[str]:
        return [e.strip().lower() for e in self.ADMIN_EMAILS.split(",") if e.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
