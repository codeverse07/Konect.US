import logging
import time
from typing import Any, Callable, Dict, Optional

from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import declarative_base, sessionmaker

from app.core.config import get_settings

logger = logging.getLogger("konect.database")
settings = get_settings()


def _normalize_db_url(raw_url: str) -> str:
    if raw_url.startswith("postgres://"):
        return "postgresql+psycopg://" + raw_url[len("postgres://"):]
    if raw_url.startswith("postgresql://"):
        return "postgresql+psycopg://" + raw_url[len("postgresql://"):]
    return raw_url


def build_connect_args(
    db_url: str,
    *,
    connect_timeout: int = 10,
    disable_prepared_statements: bool = True,
) -> Dict[str, Any]:
    timeout_sec = max(1, int(connect_timeout))
    if db_url.startswith("sqlite"):
        return {"check_same_thread": False, "timeout": timeout_sec}
    if db_url.startswith("postgresql"):
        args: Dict[str, Any] = {"connect_timeout": timeout_sec}
        if disable_prepared_statements:
            # Required for psycopg3 behind PgBouncer / Neon transaction pooling
            args["prepare_threshold"] = None
        return args
    return {}


def is_transient_db_error(exc: Exception) -> bool:
    return isinstance(exc, (OperationalError, TimeoutError, OSError))


DB_URL = _normalize_db_url(settings.DATABASE_URL)
is_sqlite = DB_URL.startswith("sqlite")
connect_args = build_connect_args(
    DB_URL,
    connect_timeout=settings.DB_CONNECT_TIMEOUT_SECONDS,
    disable_prepared_statements=settings.DB_DISABLE_PREPARED_STATEMENTS,
)

engine_kwargs: Dict[str, Any] = {
    "connect_args": connect_args,
    "pool_pre_ping": True,
    "future": True,
}
if not is_sqlite:
    engine_kwargs["pool_recycle"] = 300
    engine_kwargs["pool_timeout"] = max(5, int(settings.DB_CONNECT_TIMEOUT_SECONDS))

engine = create_engine(DB_URL, **engine_kwargs)

if is_sqlite:
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
Base = declarative_base()


def wait_for_db(
    target_engine=None,
    *,
    max_retries: Optional[int] = None,
    retry_delay_seconds: Optional[float] = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> None:
    """Checks database connectivity with bounded exponential backoff on transient failures."""
    eng = target_engine if target_engine is not None else engine
    retries = max(1, int(settings.DB_STARTUP_MAX_RETRIES if max_retries is None else max_retries))
    base_delay = max(
        0.0,
        float(settings.DB_STARTUP_RETRY_DELAY_SECONDS if retry_delay_seconds is None else retry_delay_seconds),
    )

    last_exc: Optional[Exception] = None
    for attempt in range(1, retries + 1):
        try:
            with eng.connect() as conn:
                conn.execute(text("SELECT 1"))
            if attempt > 1:
                logger.info("Database connection established on attempt %d/%d.", attempt, retries)
            return
        except Exception as exc:
            if not is_transient_db_error(exc) or attempt >= retries:
                logger.error(
                    "Database connectivity check failed permanently on attempt %d/%d (%s).",
                    attempt,
                    retries,
                    type(exc).__name__,
                )
                raise
            last_exc = exc
            delay = min(base_delay * (2 ** (attempt - 1)), 10.0)
            logger.warning(
                "Database unavailable on attempt %d/%d (%s); retrying in %.1fs.",
                attempt,
                retries,
                type(exc).__name__,
                delay,
            )
            if delay > 0:
                sleep_fn(delay)

    if last_exc is not None:
        raise last_exc


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
