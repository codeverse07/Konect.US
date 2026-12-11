import base64
import hashlib
import hmac
import json
import logging
import smtplib
import time
from unittest.mock import MagicMock, patch

import httpx
import pytest

from app.core.config import get_settings
from app.core.mailer import send_transactional_email_detailed
from app.core.security import hash_token
from app.models.harmony import AuditLog
from app.models.user import AuthToken, User


def _make_svix_headers(secret: str, svix_id: str, ts: int, body: bytes) -> dict:
    raw_secret = secret[len("whsec_") :] if secret.startswith("whsec_") else secret
    secret_bytes = base64.b64decode(raw_secret)
    signed = f"{svix_id}.{ts}.{body.decode('utf-8')}".encode("utf-8")
    sig = base64.b64encode(hmac.new(secret_bytes, signed, hashlib.sha256).digest()).decode("utf-8")
    return {
        "svix-id": svix_id,
        "svix-timestamp": str(ts),
        "svix-signature": f"v1,{sig}",
        "content-type": "application/json",
    }


@pytest.fixture
def env_override(monkeypatch):
    def _apply(**kwargs):
        for k, v in kwargs.items():
            monkeypatch.setenv(k, str(v))
        get_settings.cache_clear()
        return get_settings()

    yield _apply
    monkeypatch.undo()
    get_settings.cache_clear()


def test_resend_production_success_and_verified_sender(env_override, caplog):
    caplog.set_level(logging.INFO, logger="konect.mailer")
    env_override(
        APP_ENV="production",
        RESEND_API_KEY="re_test_secret_key_do_not_log",
        SMTP_HOST="smtp.gmail.com",
        SMTP_FROM="letsspill.in@gmail.com",  # Should align to noreply@konect.us in prod Resend
        FRONTEND_URL="https://konect.us",
    )

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.headers = {}
    mock_resp.json.return_value = {"id": "email_resend_123"}

    with patch("app.core.mailer.httpx.post", return_value=mock_resp) as post_mock, patch(
        "app.core.mailer.smtplib.SMTP"
    ) as smtp_mock:
        res = send_transactional_email_detailed(
            "user@example.com",
            "Reset your Konect.US password",
            "Reset body without secret",
            "<p>HTML body</p>",
            category="password_reset",
            idempotency_key="idem-pw-1",
        )

    assert res.accepted is True
    assert res.provider == "resend"
    assert res.status == "accepted"
    assert res.confirmation_state == "provider_accepted"
    assert res.provider_message_id == "email_resend_123"
    assert res.attempts == 1
    smtp_mock.assert_not_called()

    call_kwargs = post_mock.call_args.kwargs
    assert call_kwargs["headers"]["Idempotency-Key"] == "idem-pw-1"
    assert call_kwargs["json"]["from"] == "Konect.US <noreply@konect.us>"
    assert call_kwargs["json"]["reply_to"] == "noreply@konect.us"
    assert "re_test_secret_key_do_not_log" not in caplog.text


def test_resend_invalid_credentials_no_retry_no_smtp_fallback(env_override):
    env_override(
        APP_ENV="production",
        RESEND_API_KEY="re_bad_key",
        SMTP_HOST="smtp.gmail.com",
        EMAIL_MAX_RETRIES="2",
    )
    bad_resp = MagicMock(status_code=401, headers={})
    bad_resp.json.return_value = {"name": "validation_error"}

    with patch("app.core.mailer.httpx.post", return_value=bad_resp) as post_mock, patch(
        "app.core.mailer.smtplib.SMTP"
    ) as smtp_mock:
        res = send_transactional_email_detailed("a@example.com", "Subj", "Body")

    assert res.accepted is False
    assert res.provider == "resend"
    assert res.status == "invalid_credentials"
    assert res.attempts == 1
    assert post_mock.call_count == 1
    smtp_mock.assert_not_called()


def test_resend_provider_rejection_no_retry_no_smtp_fallback(env_override):
    env_override(
        APP_ENV="production",
        RESEND_API_KEY="re_live_key",
        SMTP_HOST="smtp.gmail.com",
        EMAIL_MAX_RETRIES="2",
    )
    rej_resp = MagicMock(status_code=422, headers={})
    rej_resp.json.return_value = {"name": "invalid_from_address"}

    with patch("app.core.mailer.httpx.post", return_value=rej_resp) as post_mock, patch(
        "app.core.mailer.smtplib.SMTP"
    ) as smtp_mock:
        res = send_transactional_email_detailed("a@example.com", "Subj", "Body")

    assert res.accepted is False
    assert res.status == "rejected"
    assert res.http_status == 422
    assert res.attempts == 1
    assert post_mock.call_count == 1
    smtp_mock.assert_not_called()


def test_resend_rate_limit_retries_with_same_idempotency_key(env_override):
    env_override(APP_ENV="production", RESEND_API_KEY="re_live_key", EMAIL_MAX_RETRIES="2")

    r429 = MagicMock(status_code=429, headers={"Retry-After": "0.1"})
    r429.json.return_value = {"name": "rate_limit_exceeded"}
    r200 = MagicMock(status_code=200, headers={})
    r200.json.return_value = {"id": "email_after_retry"}

    with patch("app.core.mailer.httpx.post", side_effect=[r429, r200]) as post_mock, patch(
        "app.core.mailer.time.sleep"
    ) as sleep_mock:
        res = send_transactional_email_detailed(
            "a@example.com",
            "Subj",
            "Body",
            idempotency_key="fixed-idem-key",
        )

    assert res.accepted is True
    assert res.attempts == 2
    assert res.provider_message_id == "email_after_retry"
    sleep_mock.assert_called_once()
    assert post_mock.call_args_list[0].kwargs["headers"]["Idempotency-Key"] == "fixed-idem-key"
    assert post_mock.call_args_list[1].kwargs["headers"]["Idempotency-Key"] == "fixed-idem-key"


def test_resend_network_error_and_timeout_in_production(env_override):
    env_override(
        APP_ENV="production",
        RESEND_API_KEY="re_live_key",
        SMTP_HOST="smtp.gmail.com",
        EMAIL_MAX_RETRIES="1",
    )

    with patch("app.core.mailer.httpx.post", side_effect=httpx.ReadTimeout("timed out")), patch(
        "app.core.mailer.time.sleep"
    ), patch("app.core.mailer.smtplib.SMTP") as smtp_mock:
        res_timeout = send_transactional_email_detailed("a@example.com", "Subj", "Body")
    assert res_timeout.accepted is False
    assert res_timeout.status == "timeout"
    assert res_timeout.attempts == 2
    smtp_mock.assert_not_called()

    with patch("app.core.mailer.httpx.post", side_effect=httpx.ConnectError("network down")), patch(
        "app.core.mailer.time.sleep"
    ), patch("app.core.mailer.smtplib.SMTP") as smtp_mock2:
        res_net = send_transactional_email_detailed("a@example.com", "Subj", "Body")
    assert res_net.accepted is False
    assert res_net.status == "network_error"
    assert res_net.attempts == 2
    smtp_mock2.assert_not_called()


def test_smtp_dev_starttls_ssl_and_failures(env_override):
    # STARTTLS success on port 587
    env_override(
        APP_ENV="development",
        RESEND_API_KEY="",
        SMTP_HOST="smtp.example.local",
        SMTP_PORT="587",
        SMTP_USER="dev@example.local",
        SMTP_PASSWORD="dev_smtp_password",
        SMTP_FROM="dev@example.local",
    )
    smtp_inst = MagicMock()
    with patch("app.core.mailer.smtplib.SMTP", return_value=smtp_inst) as smtp_cls:
        smtp_inst.__enter__.return_value = smtp_inst
        res = send_transactional_email_detailed("to@example.com", "Hello", "Plain", "<p>HTML</p>")
    assert res.accepted is True
    assert res.provider == "smtp"
    smtp_cls.assert_called_once()
    smtp_inst.starttls.assert_called_once()
    smtp_inst.login.assert_called_once_with("dev@example.local", "dev_smtp_password")
    smtp_inst.send_message.assert_called_once()

    # SSL success on port 465
    env_override(SMTP_PORT="465")
    ssl_inst = MagicMock()
    with patch("app.core.mailer.smtplib.SMTP_SSL", return_value=ssl_inst) as ssl_cls:
        ssl_inst.__enter__.return_value = ssl_inst
        res_ssl = send_transactional_email_detailed("to@example.com", "Hello", "Plain")
    assert res_ssl.accepted is True
    assert res_ssl.provider == "smtp"
    ssl_cls.assert_called_once()
    ssl_inst.send_message.assert_called_once()

    # SMTP Auth failure -> no retry
    env_override(SMTP_PORT="587", EMAIL_MAX_RETRIES="2")
    auth_fail = MagicMock()
    auth_fail.__enter__.return_value = auth_fail
    auth_fail.login.side_effect = smtplib.SMTPAuthenticationError(535, b"bad auth")
    with patch("app.core.mailer.smtplib.SMTP", return_value=auth_fail):
        res_fail = send_transactional_email_detailed("to@example.com", "Hello", "Plain")
    assert res_fail.accepted is False
    assert res_fail.status == "smtp_auth_failed"
    assert res_fail.attempts == 1


def test_brevo_smtp_port_2525_and_brevo_https_api_in_production(env_override):
    # 1. Brevo SMTP on port 2525 in production with single-sender Gmail should produce ZERO config warnings
    s = env_override(
        APP_ENV="production",
        RESEND_API_KEY="",
        BREVO_API_KEY="",
        SMTP_HOST="smtp-relay.brevo.com",
        SMTP_PORT="2525",
        SMTP_USER="brevo_login@smtp-brevo.com",
        SMTP_PASSWORD="brevo_smtp_key",
        SMTP_FROM="letsspill.in@gmail.com",
        FRONTEND_URL="https://konect-us.onrender.com",
    )
    cfg = s.validate_email_configuration()
    assert cfg["mode"] == "production_smtp"
    assert cfg["warnings"] == []
    assert cfg["sender"] == "Konect.US <letsspill.in@gmail.com>"

    smtp_inst = MagicMock()
    smtp_inst.has_extn.return_value = True
    with patch("app.core.mailer.smtplib.SMTP", return_value=smtp_inst) as smtp_cls:
        smtp_inst.__enter__.return_value = smtp_inst
        res = send_transactional_email_detailed("user@example.com", "Reset", "Body", "<p>Body</p>")
    assert res.accepted is True
    assert res.provider == "smtp"
    smtp_cls.assert_called_once_with("smtp-relay.brevo.com", 2525, timeout=15)
    smtp_inst.starttls.assert_called_once()

    # 2. Port 587 in production warns about Render blocked port
    s587 = env_override(SMTP_PORT="587")
    assert any("2525" in w for w in s587.validate_email_configuration()["warnings"])

    # 3. Brevo HTTPS API (port 443) when BREVO_API_KEY is configured
    s_api = env_override(
        BREVO_API_KEY="xkeysib-test-brevo-api-key",
        SMTP_HOST="smtp-relay.brevo.com",
        SMTP_FROM="letsspill.in@gmail.com",
    )
    assert s_api.validate_email_configuration()["mode"] == "production_brevo_api"
    ok_resp = MagicMock(status_code=201, headers={})
    ok_resp.json.return_value = {"messageId": "<brevo-msg-1>"}
    with patch("app.core.mailer.httpx.post", return_value=ok_resp) as post_mock, patch(
        "app.core.mailer.smtplib.SMTP"
    ) as smtp_mock:
        res_api = send_transactional_email_detailed("user@example.com", "Verify", "Text", "<p>HTML</p>")
    assert res_api.accepted is True
    assert res_api.provider == "brevo_api"
    assert res_api.provider_message_id == "<brevo-msg-1>"
    smtp_mock.assert_not_called()
    assert post_mock.call_args.kwargs["headers"]["api-key"] == "xkeysib-test-brevo-api-key"


def test_password_reset_production_flow_security_and_failures(client, db_session, env_override, caplog):
    caplog.set_level(logging.INFO)
    # 1. Register & verify normal user in dev
    reg = client.post(
        "/api/auth/register",
        json={
            "email": "pw_prod_user@example.com",
            "username": "pw_prod_user",
            "password": "InitialPass123!",
            "display_name": "PW User",
        },
    )
    assert reg.status_code == 201
    v_tok = reg.json()["verification_token_preview"]
    assert client.post("/api/auth/verify-email", json={"token": v_tok}).status_code == 200

    # 2. Switch to production config with Resend mocked
    env_override(
        APP_ENV="production",
        RESEND_API_KEY="re_prod_mock_key",
        FRONTEND_URL="https://app.konect.us",
    )

    captured_links = []

    def _capture_resend(*args, **kwargs):
        captured_links.append(kwargs["json"]["text"])
        resp = MagicMock(status_code=200, headers={})
        resp.json.return_value = {"id": "resend_pw_1"}
        return resp

    with patch("app.core.mailer.httpx.post", side_effect=_capture_resend):
        fp_user = client.post("/api/auth/forgot-password", json={"email": "pw_prod_user@example.com"})
        fp_missing = client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"})

    assert fp_user.status_code == 200
    assert fp_missing.status_code == 200
    # Account enumeration protection & production token hiding
    assert fp_user.json() == fp_missing.json()
    assert fp_user.json()["reset_token_preview"] is None
    assert "https://app.konect.us/?reset=" in captured_links[0]

    # Verify DB stores ONLY hash, not raw token
    raw_token = captured_links[0].split("https://app.konect.us/?reset=")[1].splitlines()[0].strip()
    user_row = db_session.query(User).filter(User.email == "pw_prod_user@example.com").first()
    tok_row = (
        db_session.query(AuthToken)
        .filter(AuthToken.user_id == user_row.id, AuthToken.token_type == "password_reset")
        .order_by(AuthToken.created_at.desc())
        .first()
    )
    assert tok_row is not None
    assert tok_row.token_hash == hash_token(raw_token)
    assert raw_token not in tok_row.token_hash
    # Reset token must NEVER appear in logs
    assert raw_token not in caplog.text

    # Single-use verification
    ok_reset = client.post("/api/auth/reset-password", json={"token": raw_token, "new_password": "NewProdPass456!"})
    assert ok_reset.status_code == 200
    reuse_reset = client.post("/api/auth/reset-password", json={"token": raw_token, "new_password": "AnotherPass789!"})
    assert reuse_reset.status_code == 400

    # Expired token rejected
    from datetime import datetime, timedelta, timezone

    exp_raw = "expired-raw-token-check"
    db_session.add(
        AuthToken(
            user_id=user_row.id,
            token_type="password_reset",
            token_hash=hash_token(exp_raw),
            expires_at=datetime.now(timezone.utc) - timedelta(minutes=5),
        )
    )
    db_session.commit()
    exp_resp = client.post("/api/auth/reset-password", json={"token": exp_raw, "new_password": "ExpiredFail123!"})
    assert exp_resp.status_code == 400
    assert "expired" in exp_resp.json()["detail"].lower()

    # Admin forgot-password produces /admin?reset= URL and logs email failure cleanly when Resend fails
    settings = get_settings()
    admin_links = []

    def _capture_admin(*args, **kwargs):
        admin_links.append(kwargs["json"]["text"])
        r = MagicMock(status_code=200, headers={})
        r.json.return_value = {"id": "resend_adm_pw"}
        return r

    with patch("app.core.mailer.httpx.post", side_effect=_capture_admin):
        fp_adm = client.post("/api/auth/forgot-password", json={"email": settings.ROOT_ADMIN_EMAIL})
    assert fp_adm.status_code == 200
    assert fp_adm.json()["reset_token_preview"] is None
    assert "https://app.konect.us/admin?reset=" in admin_links[0]

    # Failed email delivery logs error & records AuditLog without failing generic response or leaking token
    fail_resp = MagicMock(status_code=500, headers={})
    fail_resp.json.return_value = {"name": "internal_server_error"}
    with patch("app.core.mailer.httpx.post", return_value=fail_resp), patch("app.core.mailer.time.sleep"):
        fp_fail = client.post("/api/auth/forgot-password", json={"email": "pw_prod_user@example.com"})
    assert fp_fail.status_code == 200
    assert fp_fail.json()["reset_token_preview"] is None
    failed_audit = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "email_delivery_failed", AuditLog.target_id == "password_reset")
        .order_by(AuditLog.created_at.desc())
        .first()
    )
    assert failed_audit is not None


def test_admin_transactional_emails_and_resend_webhooks_and_diagnostics(client, db_session, env_override):
    secret_raw = base64.b64encode(b"super-secret-webhook-signing-key-123").decode("utf-8")
    secret = f"whsec_{secret_raw}"
    env_override(
        APP_ENV="production",
        RESEND_API_KEY="re_prod_key",
        RESEND_WEBHOOK_SECRET=secret,
        FRONTEND_URL="https://app.konect.us",
    )
    settings = get_settings()

    # Log in as root admin
    root_login = client.post(
        "/api/admin/login",
        json={"email": settings.ROOT_ADMIN_EMAIL, "password": settings.ROOT_ADMIN_INITIAL_PASSWORD},
    )
    assert root_login.status_code == 200
    root_headers = {"Authorization": f"Bearer {root_login.json()['access_token']}"}

    sent_payloads = []

    def _mock_resend(*args, **kwargs):
        sent_payloads.append(kwargs["json"])
        r = MagicMock(status_code=200, headers={})
        r.json.return_value = {"id": f"re_msg_{len(sent_payloads)}"}
        return r

    with patch("app.core.mailer.httpx.post", side_effect=_mock_resend):
        inv = client.post(
            "/api/admin/admin-invites",
            headers=root_headers,
            json={"email": "prod_adm_cand@example.com", "name": "Prod Candidate"},
        )
        assert inv.status_code == 201
        inv_id = inv.json()["id"]

        reg = client.post(
            "/api/admin/onboard/register",
            json={"email": "prod_adm_cand@example.com", "name": "Prod Candidate", "password": "CandProdPass123!"},
        )
        assert reg.status_code == 201
        assert reg.json()["verification_token_preview"] is None  # Hidden in production!

        # Extract verify token from mocked email body for test verification
        verify_msg = sent_payloads[-1]["text"]
        vtok = verify_msg.split("admin_verify=")[1].splitlines()[0].strip()
        ver = client.post("/api/admin/onboard/verify", json={"token": vtok})
        assert ver.status_code == 200

        app_resp = client.post(f"/api/admin/admin-invites/{inv_id}/approve", headers=root_headers)
        assert app_resp.status_code == 200

    # Verify invite, onboard verify, admin pending notify, and approved emails all included HTML + text + prod URL
    assert len(sent_payloads) >= 4
    assert all("html" in p and "text" in p for p in sent_payloads)
    assert "https://app.konect.us/admin?mode=register" in sent_payloads[0]["text"]
    assert "https://app.konect.us/admin" in sent_payloads[-1]["text"]

    # Webhook signature validation: invalid rejected, valid accepted & deduplicated idempotently
    ev_body = json.dumps({"type": "email.delivered", "data": {"email_id": "re_msg_1", "to": ["prod_adm_cand@example.com"]}}).encode("utf-8")
    bad_wh = client.post(
        "/api/webhooks/resend",
        content=ev_body,
        headers={"svix-id": "msg_1", "svix-timestamp": str(int(time.time())), "svix-signature": "v1,invalid"},
    )
    assert bad_wh.status_code == 401

    now_ts = int(time.time())
    good_headers = _make_svix_headers(secret, "msg_delivered_1", now_ts, ev_body)
    ok_wh = client.post("/api/webhooks/resend", content=ev_body, headers=good_headers)
    assert ok_wh.status_code == 200
    assert ok_wh.json()["duplicate"] is False

    # Replay same webhook -> idempotent duplicate: True
    dup_wh = client.post("/api/webhooks/resend", content=ev_body, headers=good_headers)
    assert dup_wh.status_code == 200
    assert dup_wh.json()["duplicate"] is True

    # Bounce webhook recorded properly
    bounce_body = json.dumps(
        {"type": "email.bounced", "data": {"email_id": "re_msg_2", "to": ["bad@example.com"], "bounce": {"type": "Permanent", "subType": "General"}}}
    ).encode("utf-8")
    bounce_headers = _make_svix_headers(secret, "msg_bounced_1", now_ts, bounce_body)
    b_wh = client.post("/api/webhooks/resend", content=bounce_body, headers=bounce_headers)
    assert b_wh.status_code == 200

    # Admin diagnostics reports summary & configuration without exposing secrets
    diag = client.get("/api/admin/email-diagnostics", headers=root_headers)
    assert diag.status_code == 200
    d_json = diag.json()
    assert d_json["configuration"]["mode"] == "production_resend"
    assert d_json["summary"]["provider_accepted"] >= 4
    assert d_json["summary"]["confirmed_delivered"] >= 1
    assert d_json["summary"]["bounced"] >= 1
    assert "re_prod_key" not in json.dumps(d_json)
    assert secret_raw not in json.dumps(d_json)
