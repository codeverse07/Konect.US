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

    # Optional SMTP / Resend email delivery
    RESEND_API_KEY: str = ""
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = "noreply@konect.us"

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def admin_email_list(self) -> List[str]:
        return [e.strip().lower() for e in self.ADMIN_EMAILS.split(",") if e.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
