import logging
from pathlib import Path
import time
from typing import Callable, Optional

from alembic import command
from alembic.config import Config

from app.core.config import get_settings
from app.core.database import engine, is_transient_db_error, wait_for_db

logger = logging.getLogger("konect.startup")


def _build_alembic_config() -> Config:
    backend_dir = Path(__file__).resolve().parents[2]
    ini_path = backend_dir / "alembic.ini"
    cfg = Config(str(ini_path))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    return cfg


def run_migrations_with_retry(
    *,
    max_retries: Optional[int] = None,
    retry_delay_seconds: Optional[float] = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> None:
    """Runs Alembic migrations after confirming DB reachability; retries only transient connection errors."""
    settings = get_settings()
    retries = max(1, int(settings.DB_STARTUP_MAX_RETRIES if max_retries is None else max_retries))
    base_delay = max(
        0.0,
        float(settings.DB_STARTUP_RETRY_DELAY_SECONDS if retry_delay_seconds is None else retry_delay_seconds),
    )

    wait_for_db(engine, max_retries=retries, retry_delay_seconds=base_delay, sleep_fn=sleep_fn)

    cfg = _build_alembic_config()
    for attempt in range(1, retries + 1):
        try:
            command.upgrade(cfg, "head")
            logger.info("Alembic migrations are up to date (head).")
            return
        except Exception as exc:
            if not is_transient_db_error(exc) or attempt >= retries:
                logger.error(
                    "Alembic migration failed on attempt %d/%d (%s).",
                    attempt,
                    retries,
                    type(exc).__name__,
                )
                raise
            delay = min(base_delay * (2 ** (attempt - 1)), 10.0)
            logger.warning(
                "Transient DB error during migration attempt %d/%d (%s); retrying in %.1fs.",
                attempt,
                retries,
                type(exc).__name__,
                delay,
            )
            if delay > 0:
                sleep_fn(delay)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s [%(name)s] %(message)s")
    run_migrations_with_retry()


if __name__ == "__main__":
    main()
