from app.services.admin import create_admin


def register(client, payload, headers):
    return client.post("/api/v1/auth/register", json=payload, headers=headers)


def test_health_and_database_readiness(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").json() == {"status": "ready", "database": "connected"}


def test_successful_registration_creates_student_without_hash(
    client, csrf_headers, student_payload
):
    response = register(client, student_payload, csrf_headers)
    assert response.status_code == 201
    assert response.json()["role"] == "student"
    assert "hashed_password" not in response.json()


def test_duplicate_registration_returns_conflict(client, csrf_headers, student_payload):
    assert register(client, student_payload, csrf_headers).status_code == 201
    response = register(client, student_payload, csrf_headers)
    assert response.status_code == 409
    assert response.json() == {"detail": "Email is already registered."}


def test_invalid_registration_is_rejected(client, csrf_headers, student_payload):
    invalid_payload = {**student_payload, "email": "not-an-email", "password": "short"}
    response = register(client, invalid_payload, csrf_headers)
    assert response.status_code == 422
    assert "input" not in str(response.json()).lower()


def test_public_registration_cannot_create_an_administrator(client, csrf_headers, student_payload):
    response = register(client, {**student_payload, "role": "admin"}, csrf_headers)
    assert response.status_code == 422


def test_registration_requires_csrf(client, student_payload):
    assert register(client, student_payload, {}).status_code == 403


def test_successful_login_sets_httponly_cookie_and_profile_survives_refresh(
    client, csrf_headers, student_payload
):
    assert register(client, student_payload, csrf_headers).status_code == 201
    response = client.post(
        "/api/v1/auth/login",
        json={"email": student_payload["email"], "password": student_payload["password"]},
        headers=csrf_headers,
    )
    assert response.status_code == 200
    assert response.json()["role"] == "student"
    assert "access_token" not in response.json()
    assert client.cookies.get("access_token")
    response_cookies = response.headers.get("set-cookie", "")
    assert "access_token=" in response_cookies
    assert "httponly" in response_cookies.lower()
    assert "samesite=lax" in response_cookies.lower()
    assert client.cookies.get("csrf_token") != csrf_headers["X-CSRF-Token"]
    assert client.get("/api/v1/auth/me").json()["email"] == student_payload["email"]
    assert client.get("/api/v1/auth/me").status_code == 200


def test_login_rejects_incorrect_credentials(client, csrf_headers, student_payload):
    assert register(client, student_payload, csrf_headers).status_code == 201
    response = client.post(
        "/api/v1/auth/login",
        json={"email": student_payload["email"], "password": "incorrect-password"},
        headers=csrf_headers,
    )
    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid email or password."}


def test_profile_requires_authentication(client):
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 401
    assert response.json() == {"detail": "Authentication required."}


def test_logout_clears_session_and_requires_csrf(client, csrf_headers, student_payload):
    assert register(client, student_payload, csrf_headers).status_code == 201
    login = client.post(
        "/api/v1/auth/login",
        json={"email": student_payload["email"], "password": student_payload["password"]},
        headers=csrf_headers,
    )
    assert login.status_code == 200
    csrf_token = client.cookies.get("csrf_token")
    response = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf_token})
    assert response.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401


def test_csrf_rejects_a_missing_or_mismatched_token(client, student_payload):
    csrf_response = client.get("/api/v1/auth/csrf")
    assert csrf_response.status_code == 200
    response = register(
        client,
        student_payload,
        {"X-CSRF-Token": "not-the-cookie-token"},
    )
    assert response.status_code == 403


def test_student_is_forbidden_from_admin_overview(client, csrf_headers, student_payload):
    assert register(client, student_payload, csrf_headers).status_code == 201
    client.post(
        "/api/v1/auth/login",
        json={"email": student_payload["email"], "password": student_payload["password"]},
        headers=csrf_headers,
    )
    assert client.get("/api/v1/admin/overview").status_code == 403


def test_admin_overview_returns_real_counts_and_admin_profile(
    client, database_session, csrf_headers, student_payload
):
    assert register(client, student_payload, csrf_headers).status_code == 201
    admin = create_admin(
        database_session,
        "Examora Admin",
        "admin@example.com",
        "Secure-admin-password-2026",
    )
    login_headers = {"X-CSRF-Token": client.cookies.get("csrf_token")}
    login = client.post(
        "/api/v1/auth/login",
        json={"email": admin.email, "password": "Secure-admin-password-2026"},
        headers=login_headers,
    )
    assert login.status_code == 200
    overview = client.get("/api/v1/admin/overview")
    assert overview.status_code == 200
    assert overview.json()["student_count"] == 1
    assert overview.json()["admin_count"] == 1
    assert overview.json()["active_user_count"] == 2
    assert overview.json()["authenticated_admin"]["role"] == "admin"
