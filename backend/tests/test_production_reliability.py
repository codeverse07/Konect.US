import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
import subprocess
import sys
import threading
import time
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy.exc import OperationalError, ProgrammingError

from app.ai_harmony.providers import provider_router
from app.core.config import get_settings
from app.core.database import build_connect_args, wait_for_db
from app.core.mailer import EmailDeliveryResult
from app.core.security import hash_password, hash_token
from app.models.harmony import AIIntervention, AuditLog
from app.models.messaging import Conversation, Room
from app.models.user import AdminInvite, PendingRegistration, User


def test_build_connect_args_for_postgres_and_sqlite():
    pg_args = build_connect_args("postgresql+psycopg://u:p@host-pooler/db", connect_timeout=7)
    assert pg_args == {"connect_timeout": 7, "prepare_threshold": None}

    pg_direct_args = build_connect_args(
        "postgresql+psycopg://u:p@host/db",
        connect_timeout=12,
        disable_prepared_statements=False,
    )
    assert pg_direct_args == {"connect_timeout": 12}

    sq_args = build_connect_args("sqlite:///./local.db", connect_timeout=8)
    assert sq_args == {"check_same_thread": False, "timeout": 8}

    # Verify psycopg3 itself recognizes both connect_timeout and prepare_threshold=None
    import inspect
    import psycopg
    from psycopg.conninfo import make_conninfo

    sig = inspect.signature(psycopg.Connection.connect)
    assert "prepare_threshold" in sig.parameters
    assert "kwargs" in sig.parameters
    assert "connect_timeout=7" in make_conninfo(connect_timeout=7)


def test_wait_for_db_retries_transient_errors_and_fails_loudly():
    attempts = {"count": 0}
    sleeps = []

    class _FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, _stmt):
            return 1

    class _FlakyEngine:
        def connect(self):
            attempts["count"] += 1
            if attempts["count"] < 3:
                raise OperationalError("SELECT 1", {}, Exception("transient db wakeup"))
            return _FakeConn()

    wait_for_db(_FlakyEngine(), max_retries=5, retry_delay_seconds=0.5, sleep_fn=sleeps.append)
    assert attempts["count"] == 3
    assert sleeps == [0.5, 1.0]

    # Permanent OperationalError exhausts retry budget and raises
    perm_attempts = {"count": 0}
    perm_sleeps = []

    class _DownEngine:
        def connect(self):
            perm_attempts["count"] += 1
            raise OperationalError("SELECT 1", {}, Exception("db down"))

    with pytest.raises(OperationalError):
        wait_for_db(_DownEngine(), max_retries=3, retry_delay_seconds=0.25, sleep_fn=perm_sleeps.append)
    assert perm_attempts["count"] == 3
    assert perm_sleeps == [0.25, 0.5]

    # Non-transient ProgrammingError fails immediately on attempt 1 (never masked)
    schema_attempts = {"count": 0}

    class _SchemaErrEngine:
        def connect(self):
            schema_attempts["count"] += 1
            raise ProgrammingError("SELECT 1", {}, Exception("bad schema"))

    with pytest.raises(ProgrammingError):
        wait_for_db(_SchemaErrEngine(), max_retries=4, retry_delay_seconds=0.5, sleep_fn=[].append)
    assert schema_attempts["count"] == 1


def test_run_migrations_with_retry_handles_transient_and_schema_errors():
    from app.core import startup

    calls = {"upgrade": 0}
    sleeps = []

    def _flaky_upgrade(_cfg, rev):
        assert rev == "head"
        calls["upgrade"] += 1
        if calls["upgrade"] == 1:
            raise OperationalError("DDL", {}, Exception("neon cold start"))

    with (
        patch.object(startup, "wait_for_db") as mock_wait,
        patch.object(startup.command, "upgrade", side_effect=_flaky_upgrade),
    ):
        startup.run_migrations_with_retry(max_retries=3, retry_delay_seconds=0.5, sleep_fn=sleeps.append)
    mock_wait.assert_called_once()
    assert calls["upgrade"] == 2
    assert sleeps == [0.5]

    # Schema error fails immediately without retry
    bad_calls = {"upgrade": 0}

    def _bad_upgrade(_cfg, _rev):
        bad_calls["upgrade"] += 1
        raise ProgrammingError("DDL", {}, Exception("duplicate column"))

    with (
        patch.object(startup, "wait_for_db"),
        patch.object(startup.command, "upgrade", side_effect=_bad_upgrade),
        pytest.raises(ProgrammingError),
    ):
        startup.run_migrations_with_retry(max_retries=3, retry_delay_seconds=0.5, sleep_fn=[].append)
    assert bad_calls["upgrade"] == 1


def test_startup_skips_create_all_in_production_and_is_idempotent(client, db_session):
    from app import main as main_mod
    import logging

    # 1. In production mode, Base.metadata.create_all must NEVER be called
    fake_prod = MagicMock(is_production=True, SEED_DEMO_DATA=False)
    with (
        patch.object(main_mod, "get_settings", return_value=fake_prod),
        patch.object(main_mod, "wait_for_db") as mock_wait,
        patch.object(main_mod.Base.metadata, "create_all") as mock_create_all,
        patch.object(main_mod, "SessionLocal", return_value=db_session),
        patch.object(db_session, "close"),
    ):
        main_mod._run_startup_db_tasks(logging.getLogger("test.startup"))
    mock_wait.assert_called_once()
    mock_create_all.assert_not_called()

    # 2. On PostgreSQL even in development, Base.metadata.create_all must NEVER be called
    fake_dev = MagicMock(is_production=False, SEED_DEMO_DATA=False)
    with (
        patch.object(main_mod, "get_settings", return_value=fake_dev),
        patch.object(main_mod, "is_sqlite", False),
        patch.object(main_mod, "wait_for_db"),
        patch.object(main_mod.Base.metadata, "create_all") as mock_create_all_pg,
        patch.object(main_mod, "SessionLocal", return_value=db_session),
        patch.object(db_session, "close"),
    ):
        main_mod._run_startup_db_tasks(logging.getLogger("test.startup"))
    mock_create_all_pg.assert_not_called()

    # 3. Repeated startups are idempotent (single root admin, expired pending rows cleaned)
    expired = PendingRegistration(
        email="stale_restart@example.com",
        username="stale_restart",
        display_name="Stale",
        password_hash=hash_password("Pass12345!"),
        token_hash=hash_token("stale-tok-xyz"),
        expires_at=datetime.now(timezone.utc) - timedelta(hours=2),
    )
    db_session.add(expired)
    db_session.commit()

    for _ in range(3):
        main_mod.ensure_root_admin(db_session)
        main_mod.auth.purge_expired_pending_registrations(db_session)

    root_email = get_settings().ROOT_ADMIN_EMAIL.lower().strip()
    assert db_session.query(User).filter(User.email == root_email).count() == 1
    assert db_session.query(PendingRegistration).filter(PendingRegistration.email == "stale_restart@example.com").count() == 0


def test_health_endpoint_is_lightweight_and_independent_of_ollama(client, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "auto")
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:1")
    get_settings.cache_clear()
    try:
        with patch.object(provider_router, "status", side_effect=AssertionError("health must not call provider_router.status()")):
            t0 = time.monotonic()
            res = client.get("/api/health")
            elapsed = time.monotonic() - t0
    finally:
        monkeypatch.delenv("LLM_PROVIDER", raising=False)
        monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
        get_settings.cache_clear()

    assert res.status_code == 200
    assert elapsed < 0.5
    data = res.json()
    for key in (
        "status",
        "app",
        "env",
        "database_dialect",
        "demo_accounts_enabled",
        "llm_provider",
        "active_llm_provider",
        "active_llm_model",
        "active_llm_base_url",
        "last_llm_error",
        "llm_configured",
        "personality_engine_enabled",
        "personality_effective_mode",
        "personality_observation_only",
    ):
        assert key in data
    assert data["status"] == "ok"


def test_admin_overview_uses_sql_aggregates_without_llm_probe(client, db_session):
    settings = get_settings()
    root_login = client.post(
        "/api/admin/login",
        json={"email": settings.ROOT_ADMIN_EMAIL, "password": settings.ROOT_ADMIN_INITIAL_PASSWORD},
    )
    assert root_login.status_code == 200
    headers = {"Authorization": f"Bearer {root_login.json()['access_token']}"}

    root_user = db_session.query(User).filter(User.email == settings.ROOT_ADMIN_EMAIL.lower().strip()).first()
    assert root_user is not None
    room = Room(room_type="sanctuary", title="Agg Test Room", owner_user_id=root_user.id, ai_enabled=True)
    db_session.add(room)
    db_session.flush()
    conv = Conversation(room_id=room.id, kind="sanctuary", title="Agg Test Conv", mode="sanctuary")
    db_session.add(conv)
    db_session.flush()

    db_session.add_all(
        [
            AIIntervention(
                room_id=room.id,
                conversation_id=conv.id,
                gate_route="ALLOW",
                decision_type="RESPOND",
                reason="test",
                latency_ms=100,
                token_count=40,
            ),
            AIIntervention(
                room_id=room.id,
                conversation_id=conv.id,
                gate_route="ALLOW",
                decision_type="SILENCE",
                reason="test",
                latency_ms=300,
                token_count=10,
            ),
        ]
    )
    db_session.commit()

    with patch.object(provider_router, "status", side_effect=AssertionError("overview must not probe live LLM")):
        res = client.get("/api/admin/overview", headers=headers)
    assert res.status_code == 200
    ai_stats = res.json()["ai_harmony"]
    assert ai_stats["total_evaluations"] >= 2
    assert ai_stats["spoken_interventions"] >= 1
    assert ai_stats["deliberate_silences"] >= 1
    assert ai_stats["total_tokens"] >= 50
    assert ai_stats["avg_latency_ms"] > 0
    assert "active_provider" in ai_stats["provider"]


def test_email_delivery_failure_does_not_block_verify_or_health(client, db_session):
    from app.api import auth as auth_mod

    raw_token = "adm-verify-nonblocking-token-123456"
    cand_email = "slow_mail_cand@example.com"
    pending = PendingRegistration(
        email=cand_email,
        username=f"adm_cand_{hash_token(cand_email)[:8]}",
        display_name="Slow Mail Candidate",
        password_hash=hash_password("StrongAdminPass123!"),
        token_hash=hash_token(raw_token),
        is_admin_candidate=True,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=2),
    )
    invite = AdminInvite(email=cand_email, candidate_name="Slow Mail Candidate", status="pending_verification")
    db_session.add_all([pending, invite])
    db_session.commit()

    started = threading.Event()
    finished = threading.Event()

    def _slow_failing_email(*args, **kwargs):
        started.set()
        time.sleep(0.8)
        finished.set()
        return EmailDeliveryResult(
            accepted=False,
            provider="smtp",
            status="timeout",
            attempts=1,
            error_code="simulated_timeout",
        )

    with patch.object(auth_mod, "send_transactional_email_detailed", side_effect=_slow_failing_email):
        t0 = time.monotonic()
        ver = client.post("/api/auth/verify-email", json={"token": raw_token})
        ver_elapsed = time.monotonic() - t0

        # Concurrent health check stays fast while background email worker is sleeping/failing
        ht0 = time.monotonic()
        health = client.get("/api/health")
        health_elapsed = time.monotonic() - ht0

        assert ver.status_code == 200
        assert ver.json()["admin_pending_approval"] is True
        assert ver_elapsed < 0.6
        assert health.status_code == 200
        assert health_elapsed < 0.3
        assert started.wait(timeout=2.0)
        assert finished.wait(timeout=3.0)

    # Give audit DB commit a brief beat after worker signals finish
    deadline = time.monotonic() + 2.0
    audit_row = None
    while time.monotonic() < deadline:
        db_session.expire_all()
        audit_row = (
            db_session.query(AuditLog)
            .filter(AuditLog.action == "email_delivery_failed", AuditLog.target_id == "admin_pending_notify")
            .order_by(AuditLog.created_at.desc())
            .first()
        )
        if audit_row is not None:
            break
        time.sleep(0.05)

    assert audit_row is not None
    assert audit_row.outcome == "denied"


def test_security_module_defers_bcrypt_hash_on_import():
    code = (
        "import bcrypt, sys; "
        "calls = []; "
        "orig = bcrypt.hashpw; "
        "bcrypt.hashpw = lambda *a, **k: (calls.append(1), orig(*a, **k))[1]; "
        "import app.core.security as s; "
        "assert len(calls) == 0, f'Expected 0 bcrypt calls on import, got {len(calls)}'; "
        "s.dummy_verify_password('wrong'); "
        "assert len(calls) == 1, f'Expected 1 lazy bcrypt call, got {len(calls)}'; "
        "s.dummy_verify_password('still-wrong'); "
        "assert len(calls) == 1, f'Expected cached hash reuse, got {len(calls)}'; "
        "print('LAZY_BCRYPT_OK')"
    )
    backend_dir = Path(__file__).resolve().parents[1]
    proc = subprocess.run([sys.executable, "-c", code], cwd=str(backend_dir), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
    assert "LAZY_BCRYPT_OK" in proc.stdout


def test_websocket_auth_and_ping_pong(client):
    settings = get_settings()
    login_res = client.post(
        "/api/admin/login",
        json={"email": settings.ROOT_ADMIN_EMAIL, "password": settings.ROOT_ADMIN_INITIAL_PASSWORD},
    )
    assert login_res.status_code == 200
    token = login_res.json()["access_token"]

    with client.websocket_connect(f"/ws?token={token}") as ws:
        ws.send_json({"type": "ping"})
        reply = ws.receive_json()
        assert reply == {"type": "pong"}
