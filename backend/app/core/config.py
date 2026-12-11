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

    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"

    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = "claude-3-5-haiku-latest"

    # AI Harmony deterministic policy defaults
    HARMONY_COOLDOWN_SECONDS: int = 10
    HARMONY_MIN_MESSAGES_BETWEEN_INTERVENTIONS: int = 1
    HARMONY_CONFIDENCE_THRESHOLD: float = 0.55

    # Root Admin bootstrap (cannot self-register as admin via public signup)
    ROOT_ADMIN_EMAIL: str = "letsspill.in@gmail.com"
    ROOT_ADMIN_USERNAME: str = "root_admin"
    ROOT_ADMIN_INITIAL_PASSWORD: str = "KonectRoot#2026!"
    ADMIN_EMAILS: str = ""

    # Rate limit defaults
    RATE_LIMIT_REQUESTS_PER_MINUTE: int = 120

    # Transactional Email Delivery (Resend in production, SMTP in local dev)
    RESEND_API_KEY: str = ""
    RESEND_WEBHOOK_SECRET: str = ""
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
    def effective_sender_email(self) -> str:
        if self.EMAIL_FROM_ADDRESS.strip():
            return self.EMAIL_FROM_ADDRESS.strip()
        smtp_from = self.SMTP_FROM.strip()
        if self.is_production and self.RESEND_API_KEY.strip():
            # Ensure Resend production never accidentally sends with a webmail address
            if smtp_from and not smtp_from.lower().endswith("@gmail.com"):
                return smtp_from
            return "noreply@konect.us"
        return smtp_from or self.SMTP_USER.strip() or "noreply@konect.us"

    @property
    def effective_reply_to(self) -> str:
        return self.EMAIL_REPLY_TO.strip() or self.effective_sender_email

    def validate_email_configuration(self) -> dict:
        warnings: List[str] = []
        sender = self.effective_sender_email
        sender_domain = sender.split("@")[-1].lower() if "@" in sender else ""
        has_resend = bool(self.RESEND_API_KEY.strip())
        has_smtp = bool(self.SMTP_HOST.strip())
        has_webhook_secret = bool(self.RESEND_WEBHOOK_SECRET.strip())

        if self.is_production:
            mode = "production_resend" if has_resend else "unconfigured"
            if not has_resend:
                warnings.append("RESEND_API_KEY is missing in production; transactional emails cannot be sent.")
            if sender_domain != "konect.us":
                warnings.append(f"Sender domain '{sender_domain}' does not match verified konect.us domain.")
            if not has_webhook_secret:
                warnings.append("RESEND_WEBHOOK_SECRET is not set; Resend delivery/bounce webhook verification is disabled.")
            if "localhost" in self.FRONTEND_URL or "127.0.0.1" in self.FRONTEND_URL:
                warnings.append("FRONTEND_URL still points to localhost in production.")
        else:
            mode = "development_resend" if has_resend else ("development_smtp" if has_smtp else "development_preview")

        return {
            "mode": mode,
            "is_production": self.is_production,
            "resend_configured": has_resend,
            "smtp_configured": has_smtp,
            "webhook_secret_configured": has_webhook_secret,
            "sender": f"{self.EMAIL_FROM_NAME} <{sender}>",
            "reply_to": self.effective_reply_to,
            "frontend_url": self.FRONTEND_URL.rstrip("/"),
            "warnings": warnings,
        }

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def admin_email_list(self) -> List[str]:
        return [e.strip().lower() for e in self.ADMIN_EMAILS.split(",") if e.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
