import os
import tempfile
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

# Configure test DB before importing app modules
_tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp.close()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp.name}"
os.environ["LLM_PROVIDER"] = "local_fallback"
os.environ["APP_ENV"] = "development"
os.environ["SMTP_HOST"] = ""
os.environ["HARMONY_COOLDOWN_SECONDS"] = "0"
os.environ["HARMONY_MIN_MESSAGES_BETWEEN_INTERVENTIONS"] = "1"
# Keep shared testclient IP from tripping production rate limits across unrelated E2E tests
os.environ["AUTH_REGISTER_IP_LIMIT"] = "500"
os.environ["AUTH_REGISTER_ID_LIMIT"] = "50"
os.environ["AUTH_LOGIN_IP_LIMIT"] = "500"
os.environ["AUTH_LOGIN_ID_MAX_FAILURES"] = "50"
os.environ["AUTH_PASSWORD_IP_LIMIT"] = "500"
os.environ["AUTH_PASSWORD_ID_LIMIT"] = "50"
os.environ["AUTH_VERIFY_IP_LIMIT"] = "500"

from app.core.database import Base, get_db  # noqa: E402
from app.main import app as fastapi_app  # noqa: E402
import app.api.messaging as messaging_module  # noqa: E402
import app.api.ws as ws_module  # noqa: E402
import app.models  # noqa: E402, F401


engine = create_engine(
    f"sqlite:///{_tmp.name}",
    connect_args={"check_same_thread": False},
    future=True,
)


@event.listens_for(engine, "connect")
def _fk_pragma(dbapi_connection, _):
    cur = dbapi_connection.cursor()
    cur.execute("PRAGMA foreign_keys=ON")
    cur.close()


TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="module")
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    fastapi_app.dependency_overrides[get_db] = override_get_db
    orig_ws_session = ws_module.SessionLocal
    orig_msg_session = messaging_module.SessionLocal
    ws_module.SessionLocal = TestingSessionLocal
    messaging_module.SessionLocal = TestingSessionLocal
    with TestClient(fastapi_app) as c:
        yield c
    ws_module.SessionLocal = orig_ws_session
    messaging_module.SessionLocal = orig_msg_session
    fastapi_app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def db_session():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
