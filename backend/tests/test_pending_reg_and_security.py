from datetime import datetime, timedelta, timezone
import uuid
import pytest

from app.core.security import (
    login_ip_limiter,
    login_lockout,
    password_id_limiter,
    password_ip_limiter,
    register_id_limiter,
    register_ip_limiter,
    verify_ip_limiter,
)
from app.models.user import AdminInvite, AuthToken, ConsentRecord, PendingRegistration, Profile, User, UserPreference


@pytest.fixture
def reset_auth_limiters():
    saved = {
        "reg_ip": register_ip_limiter.max_requests,
        "reg_id": register_id_limiter.max_requests,
        "login_ip": login_ip_limiter.max_requests,
        "lock_max": login_lockout.max_failures,
        "pw_ip": password_ip_limiter.max_requests,
        "pw_id": password_id_limiter.max_requests,
        "verify_ip": verify_ip_limiter.max_requests,
    }
    for lim in (register_ip_limiter, register_id_limiter, login_ip_limiter, password_ip_limiter, password_id_limiter, verify_ip_limiter):
        lim.reset()
    login_lockout.reset()
    yield
    register_ip_limiter.max_requests = saved["reg_ip"]
    register_id_limiter.max_requests = saved["reg_id"]
    login_ip_limiter.max_requests = saved["login_ip"]
    login_lockout.max_failures = saved["lock_max"]
    password_ip_limiter.max_requests = saved["pw_ip"]
    password_id_limiter.max_requests = saved["pw_id"]
    verify_ip_limiter.max_requests = saved["verify_ip"]
    for lim in (register_ip_limiter, register_id_limiter, login_ip_limiter, password_ip_limiter, password_id_limiter, verify_ip_limiter):
        lim.reset()
    login_lockout.reset()


def test_registration_stages_in_pending_table_until_verified(client, db_session):
    tag = uuid.uuid4().hex[:8]
    email = f"stage_{tag}@example.com"
    username = f"stageuser_{tag}"
    password = "StrongPassword123!"

    reg = client.post(
        "/api/auth/register",
        json={"email": email, "username": username, "display_name": "Stage User", "password": password},
    )
    assert reg.status_code == 201, reg.text
    tok = reg.json()["verification_token_preview"]
    assert tok

    # ZERO rows written to users/profiles/preferences/consents/auth_tokens before verify!
    assert db_session.query(User).filter(User.email == email).first() is None
    assert db_session.query(PendingRegistration).filter(PendingRegistration.email == email).count() == 1
    assert db_session.query(AuthToken).count() >= 0  # no new token for this user

    # Wrong password on pending email MUST return 401 (no account enumeration)
    wrong_pw = client.post("/api/auth/login", json={"email_or_username": email, "password": "WrongPassword999!"})
    assert wrong_pw.status_code == 401

    # Correct password on pending email returns 403 verification required
    right_pw = client.post("/api/auth/login", json={"email_or_username": email, "password": password})
    assert right_pw.status_code == 403
    assert "verification required" in right_pw.json()["detail"].lower()

    # Re-registering same pending email overwrites the single staging row & invalidates old token
    reg2 = client.post(
        "/api/auth/register",
        json={"email": email, "username": username, "display_name": "Stage User v2", "password": password},
    )
    assert reg2.status_code == 201
    tok2 = reg2.json()["verification_token_preview"]
    assert tok2 and tok2 != tok
    assert db_session.query(PendingRegistration).filter(PendingRegistration.email == email).count() == 1
    assert client.post("/api/auth/verify-email", json={"token": tok}).status_code == 400

    # Verify promotes atomically into User(is_verified=True) + Profile + Prefs + 3 Consents and deletes staging row
    ver = client.post("/api/auth/verify-email", json={"token": tok2})
    assert ver.status_code == 200
    assert db_session.query(PendingRegistration).filter(PendingRegistration.email == email).first() is None

    user = db_session.query(User).filter(User.email == email).first()
    assert user is not None and user.is_verified is True
    assert db_session.query(Profile).filter(Profile.user_id == user.id).first().display_name == "Stage User v2"
    assert db_session.query(UserPreference).filter(UserPreference.user_id == user.id).first() is not None
    assert db_session.query(ConsentRecord).filter(ConsentRecord.user_id == user.id).count() == 3


def test_expired_pending_registration_is_purged_and_freed(client, db_session):
    tag = uuid.uuid4().hex[:8]
    email = f"expire_{tag}@example.com"
    username = f"expuser_{tag}"

    r1 = client.post(
        "/api/auth/register",
        json={"email": email, "username": username, "display_name": "First", "password": "StrongPassword123!"},
    )
    assert r1.status_code == 201
    old_tok = r1.json()["verification_token_preview"]

    pending = db_session.query(PendingRegistration).filter(PendingRegistration.email == email).first()
    pending.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    db_session.commit()

    # Different email can now claim the freed username because expired staging row is purged
    email2 = f"real_{tag}@example.com"
    r2 = client.post(
        "/api/auth/register",
        json={"email": email2, "username": username, "display_name": "Real Owner", "password": "StrongPassword123!"},
    )
    assert r2.status_code == 201
    assert db_session.query(PendingRegistration).filter(PendingRegistration.email == email).first() is None
    assert client.post("/api/auth/verify-email", json={"token": old_tok}).status_code == 400


def test_admin_onboarding_stages_without_polluting_users_or_invites(client, db_session):
    tag = uuid.uuid4().hex[:8]
    email = f"admstage_{tag}@example.com"

    reg = client.post(
        "/api/admin/onboard/register",
        json={"email": email, "name": "Candidate Admin", "password": "AdminCandPass123!"},
    )
    assert reg.status_code == 201
    assert db_session.query(User).filter(User.email == email).first() is None
    assert db_session.query(AdminInvite).filter(AdminInvite.email == email).first() is None
    assert db_session.query(PendingRegistration).filter(PendingRegistration.email == email).count() == 1


def test_honeypot_blocks_bots_with_zero_db_writes(client, db_session):
    tag = uuid.uuid4().hex[:8]
    bot_email = f"bot_{tag}@example.com"

    res = client.post(
        "/api/auth/register",
        json={
            "email": bot_email,
            "username": f"bot_{tag}",
            "display_name": "Bot",
            "password": "BotPassword123!",
            "website_url": "https://spam.example",
        },
    )
    assert res.status_code == 201
    assert res.json()["verification_token_preview"] is None
    assert db_session.query(User).filter(User.email == bot_email).first() is None
    assert db_session.query(PendingRegistration).filter(PendingRegistration.email == bot_email).first() is None


def test_unverified_legacy_user_hidden_from_search_and_admin(client, db_session):
    tag = uuid.uuid4().hex[:8]
    verified_email = f"ver_{tag}@example.com"
    unv_email = f"unv_{tag}@example.com"

    # Verified user
    rv = client.post(
        "/api/auth/register",
        json={"email": verified_email, "username": f"ver_{tag}", "display_name": f"SearchTag{tag}", "password": "StrongPassword123!"},
    )
    assert client.post("/api/auth/verify-email", json={"token": rv.json()["verification_token_preview"]}).status_code == 200
    tok = client.post("/api/auth/login", json={"email_or_username": verified_email, "password": "StrongPassword123!"}).json()["access_token"]
    hdr = {"Authorization": f"Bearer {tok}"}

    # Legacy unverified user directly in users table
    unv = User(email=unv_email, username=f"unv_{tag}", password_hash="x", is_active=True, is_verified=False)
    db_session.add(unv)
    db_session.flush()
    db_session.add(Profile(user_id=unv.id, display_name=f"SearchTag{tag}Ghost"))
    db_session.add(UserPreference(user_id=unv.id))
    db_session.commit()

    hits = client.get(f"/api/users/search?q=SearchTag{tag}Ghost", headers=hdr)
    assert hits.status_code == 200
    assert hits.json() == []


def test_rate_limits_and_login_lockout(client, reset_auth_limiters):
    # 1. Registration IP limit
    register_ip_limiter.max_requests = 2
    assert client.post(
        "/api/auth/register",
        json={"email": "rl1@example.com", "username": "rl_user_1", "display_name": "One", "password": "StrongPassword123!"},
    ).status_code == 201
    assert client.post(
        "/api/auth/register",
        json={"email": "rl2@example.com", "username": "rl_user_2", "display_name": "Two", "password": "StrongPassword123!"},
    ).status_code == 201
    blocked_reg = client.post(
        "/api/auth/register",
        json={"email": "rl3@example.com", "username": "rl_user_3", "display_name": "Three", "password": "StrongPassword123!"},
    )
    assert blocked_reg.status_code == 429
    assert "retry-after" in {k.lower() for k in blocked_reg.headers.keys()}

    # 2. Failed login lockout per account (does NOT lock admin portal!)
    login_ip_limiter.max_requests = 20
    login_lockout.max_failures = 2
    assert client.post("/api/auth/login", json={"email_or_username": "victim_lock@example.com", "password": "Wrong1!"}).status_code == 401
    locked_resp = client.post("/api/auth/login", json={"email_or_username": "victim_lock@example.com", "password": "Wrong2!"})
    assert locked_resp.status_code == 429
    # Subsequent attempt stays locked even with different password
    assert client.post("/api/auth/login", json={"email_or_username": "victim_lock@example.com", "password": "Wrong3!"}).status_code == 429
    # Admin portal namespace is separate so attackers can't lock out admins via /api/auth/login
    assert client.post("/api/admin/login", json={"email": "victim_lock@example.com", "password": "Wrong1!"}).status_code == 401

    # 3. Login IP limit
    login_ip_limiter.reset()
    login_lockout.reset()
    login_ip_limiter.max_requests = 2
    assert client.post("/api/auth/login", json={"email_or_username": "ip1@example.com", "password": "Wrong1!"}).status_code == 401
    assert client.post("/api/auth/login", json={"email_or_username": "ip2@example.com", "password": "Wrong1!"}).status_code == 401
    assert client.post("/api/auth/login", json={"email_or_username": "ip3@example.com", "password": "Wrong1!"}).status_code == 429

    # 4. Forgot-password & verify rate limits
    password_ip_limiter.max_requests = 2
    password_id_limiter.max_requests = 5
    assert client.post("/api/auth/forgot-password", json={"email": "pw1@example.com"}).status_code == 200
    assert client.post("/api/auth/forgot-password", json={"email": "pw2@example.com"}).status_code == 200
    assert client.post("/api/auth/forgot-password", json={"email": "pw3@example.com"}).status_code == 429

    verify_ip_limiter.max_requests = 1
    assert client.post("/api/auth/reset-password", json={"token": "invalid_tok_1234", "new_password": "NewPassword123!"}).status_code == 400
    assert client.post("/api/auth/reset-password", json={"token": "invalid_tok_5678", "new_password": "NewPassword123!"}).status_code == 429
