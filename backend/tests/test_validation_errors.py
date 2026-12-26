import uuid


def _register_and_login(client):
    tag = uuid.uuid4().hex[:8]
    email = f"valtest_{tag}@example.com"
    username = f"valuser_{tag}"
    password = "StrongPassword123!"
    reg = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "username": username,
            "display_name": "Validation Tester",
            "password": password,
        },
    )
    assert reg.status_code == 201, reg.text
    token = reg.json().get("verification_token_preview")
    assert token
    verify = client.post("/api/auth/verify-email", json={"token": token})
    assert verify.status_code == 200, verify.text
    login = client.post("/api/auth/login", json={"email_or_username": email, "password": password})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_register_short_username_returns_friendly_message(client):
    res = client.post(
        "/api/auth/register",
        json={
            "email": "shortuser@example.com",
            "username": "a",
            "display_name": "Test User",
            "password": "StrongPassword123!",
        },
    )
    assert res.status_code == 422
    body = res.json()
    assert isinstance(body["detail"], str)
    assert body["detail"] == "Username must be at least 3 characters."
    assert "string_too_short" not in res.text
    assert "loc" not in body


def test_register_invalid_username_pattern_returns_friendly_message(client):
    res = client.post(
        "/api/auth/register",
        json={
            "email": "badpat@example.com",
            "username": "bad user!",
            "display_name": "Test User",
            "password": "StrongPassword123!",
        },
    )
    assert res.status_code == 422
    assert res.json()["detail"] == (
        "Username can only contain letters, numbers, dots (.), hyphens (-), and underscores (_)."
    )


def test_register_invalid_email_returns_friendly_message(client):
    res = client.post(
        "/api/auth/register",
        json={
            "email": "not-an-email",
            "username": "validuser1",
            "display_name": "Test User",
            "password": "StrongPassword123!",
        },
    )
    assert res.status_code == 422
    assert res.json()["detail"] == "Please enter a valid email address."


def test_register_short_password_does_not_echo_input(client):
    secret_short = "pw123"
    res = client.post(
        "/api/auth/register",
        json={
            "email": "shortpw@example.com",
            "username": "validuser2",
            "display_name": "Test User",
            "password": secret_short,
        },
    )
    assert res.status_code == 422
    assert res.json()["detail"] == "Password must be at least 8 characters."
    assert secret_short not in res.text


def test_dashboard_endpoints_return_friendly_validation_errors(client):
    headers = _register_and_login(client)

    bridge_res = client.post("/api/bridge/sessions", json={"title": "a", "mode": "understand"}, headers=headers)
    assert bridge_res.status_code == 422
    assert bridge_res.json()["detail"] == "Title must be at least 2 characters."

    safety_res = client.post(
        "/api/safety/reports",
        json={"category": "human_escalation", "severity": "medium", "description": "hi"},
        headers=headers,
    )
    assert safety_res.status_code == 422
    assert safety_res.json()["detail"] == "Please provide a brief description (at least 5 characters)."

    del_res = client.post(
        "/api/auth/delete-account",
        json={"password": "StrongPassword123!", "confirmation_text": "delete"},
        headers=headers,
    )
    assert del_res.status_code == 422
    assert del_res.json()["detail"] == "Please type DELETE in all caps to confirm account deletion."

    override_res = client.post(
        "/api/personality/inferred/override",
        json={"dimension_key": "nonexistent_dim", "new_score": 50},
        headers=headers,
    )
    assert override_res.status_code == 400
    assert override_res.json()["detail"] == "Please choose a valid preference setting."


def test_malformed_json_returns_friendly_message(client):
    res = client.post(
        "/api/auth/register",
        content=b"{not valid json",
        headers={"Content-Type": "application/json"},
    )
    assert res.status_code == 422
    assert res.json()["detail"] == "Invalid request data. Please refresh and try again."
