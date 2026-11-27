from app.models.proctoring import (
    BiometricConsent,
    EnrollmentStatus,
    FaceEnrollment,
    ProctoringSession,
    SessionStatus,
)
from app.models.user import User, UserRole
from app.services.admin import create_admin


def sign_in_student(client, headers, payload):
    assert client.post("/api/v1/auth/register", json=payload, headers=headers).status_code == 201
    response = client.post(
        "/api/v1/auth/login",
        json={"email": payload["email"], "password": payload["password"]},
        headers=headers,
    )
    assert response.status_code == 200
    return {"X-CSRF-Token": client.cookies.get("csrf_token")}


def test_student_consent_session_history_and_csrf(client, csrf_headers, student_payload):
    headers = sign_in_student(client, csrf_headers, student_payload)
    assert client.get("/api/v1/proctoring/consent").json()["granted"] is False
    denied = client.post("/api/v1/proctoring/sessions", json={}, headers=headers)
    assert denied.status_code == 403

    granted = client.post(
        "/api/v1/proctoring/consent",
        json={"granted": True, "policy_version": "2026-11"},
        headers=headers,
    )
    assert granted.status_code == 200
    assert granted.json()["granted"] is True

    created = client.post(
        "/api/v1/proctoring/sessions",
        json={"label": "Practice session", "client_metadata": {"browser": "test"}},
        headers=headers,
    )
    assert created.status_code == 201
    session_id = created.json()["id"]
    assert created.json()["details"]["raw_media_recorded"] is False
    history = client.get("/api/v1/proctoring/sessions")
    assert history.status_code == 200
    assert history.json()["total"] == 1
    assert history.json()["sessions"][0]["id"] == session_id

    no_csrf = client.post(f"/api/v1/proctoring/sessions/{session_id}/terminate", headers={})
    assert no_csrf.status_code == 403
    ended = client.post(f"/api/v1/proctoring/sessions/{session_id}/complete", headers=headers)
    assert ended.status_code == 200
    assert ended.json()["status"] == "completed"


def test_session_ownership_and_role_boundaries(
    client, database_session, csrf_headers, student_payload
):
    headers = sign_in_student(client, csrf_headers, student_payload)
    user = database_session.query(User).filter_by(email=student_payload["email"]).one()
    other = User(
        full_name="Other Student",
        email="other-phase3@example.com",
        hashed_password="unused-test-hash",
        role=UserRole.STUDENT,
    )
    database_session.add(other)
    database_session.commit()
    other_session = ProctoringSession(
        user_id=other.id,
        status=SessionStatus.COMPLETED,
        label="Other student session",
        frame_count=0,
        event_count=0,
        details={},
    )
    database_session.add(other_session)
    database_session.commit()
    assert client.get(f"/api/v1/proctoring/sessions/{other_session.id}").status_code == 404

    admin = create_admin(
        database_session,
        "Phase 3 Admin",
        "phase3-admin@example.com",
        "Secure-admin-password-2026",
    )
    assert user.role == UserRole.STUDENT
    client.post("/api/v1/auth/logout", headers=headers)
    current_csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    login = client.post(
        "/api/v1/auth/login",
        json={"email": admin.email, "password": "Secure-admin-password-2026"},
        headers={"X-CSRF-Token": current_csrf},
    )
    assert login.status_code == 200
    assert client.get("/api/v1/proctoring/consent").status_code == 403
    assert client.get("/api/v1/admin/proctoring/sessions").status_code == 200


def test_browser_event_human_review_and_admin_filters(
    client, database_session, csrf_headers, student_payload
):
    headers = sign_in_student(client, csrf_headers, student_payload)
    client.post("/api/v1/proctoring/consent", json={"granted": True}, headers=headers)
    created = client.post("/api/v1/proctoring/sessions", json={}, headers=headers)
    session_id = created.json()["id"]
    observation = client.post(
        f"/api/v1/proctoring/sessions/{session_id}/events/browser",
        json={"event_type": "tab_hidden", "details": {"visibility": "hidden"}},
        headers=headers,
    )
    assert observation.status_code == 200
    assert observation.json()["event"]["event_type"] == "tab_hidden"
    assert observation.json()["event"]["review_status"] == "pending"
    assert client.get("/api/v1/admin/proctoring/events").status_code == 403

    admin = create_admin(
        database_session,
        "Review Admin",
        "phase3-review@example.com",
        "Secure-admin-password-2026",
    )
    client.post("/api/v1/auth/logout", headers=headers)
    current_csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    client.post(
        "/api/v1/auth/login",
        json={"email": admin.email, "password": "Secure-admin-password-2026"},
        headers={"X-CSRF-Token": current_csrf},
    )
    review_headers = {"X-CSRF-Token": client.cookies.get("csrf_token")}
    filtered = client.get("/api/v1/admin/proctoring/events?status=pending&category=browser")
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    event_id = filtered.json()["events"][0]["id"]
    reviewed = client.patch(
        f"/api/v1/admin/proctoring/events/{event_id}/review",
        json={"status": "reviewed", "notes": "Reviewed with session context."},
        headers=review_headers,
    )
    assert reviewed.status_code == 200
    assert reviewed.json()["review_status"] == "reviewed"
    assert reviewed.json()["review_notes"] == "Reviewed with session context."
    assert client.get("/api/v1/admin/proctoring/events?status=pending").json()["total"] == 0


def test_audio_level_event_stores_only_derived_metrics(client, csrf_headers, student_payload):
    headers = sign_in_student(client, csrf_headers, student_payload)
    client.post("/api/v1/proctoring/consent", json={"granted": True}, headers=headers)
    session = client.post("/api/v1/proctoring/sessions", json={}, headers=headers).json()
    response = client.post(
        f"/api/v1/proctoring/sessions/{session['id']}/events/audio",
        json={"rms": 0.2, "peak": 0.5, "duration_seconds": 4},
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["analysis"]["sustained"] is True
    event = response.json()["event"]
    assert event["event_type"] == "audio_sustained_sound"
    assert event["details"]["rms"] == 0.2
    assert "audio" not in event["details"]


def test_enrollment_status_and_delete_endpoint_never_return_template(
    client, database_session, csrf_headers, student_payload
):
    headers = sign_in_student(client, csrf_headers, student_payload)
    client.post("/api/v1/proctoring/consent", json={"granted": True}, headers=headers)
    user = database_session.query(User).filter_by(email=student_payload["email"]).one()
    consent = database_session.query(BiometricConsent).filter_by(user_id=user.id).one()
    database_session.add(
        FaceEnrollment(
            user_id=user.id,
            consent_id=consent.id,
            status=EnrollmentStatus.ACTIVE,
            embedding_backend="sface",
            embedding_model="SFace",
            embedding_version="2021dec",
            embedding_dimension=128,
            sample_count=4,
            quality_score=0.85,
            template_ciphertext="encrypted-placeholder",
            template_sha256="a" * 64,
            details={"raw_images_stored": False},
        )
    )
    database_session.commit()

    status_response = client.get("/api/v1/proctoring/enrollment")
    assert status_response.status_code == 200
    assert status_response.json()["enrolled"] is True
    assert "template_ciphertext" not in status_response.json()
    deleted = client.delete("/api/v1/proctoring/enrollment", headers=headers)
    assert deleted.status_code == 204
    assert client.get("/api/v1/proctoring/enrollment").json()["enrolled"] is False


def test_consent_withdrawal_deletes_enrollment_and_stops_active_session(
    client, database_session, csrf_headers, student_payload
):
    headers = sign_in_student(client, csrf_headers, student_payload)
    client.post("/api/v1/proctoring/consent", json={"granted": True}, headers=headers)
    user = database_session.query(User).filter_by(email=student_payload["email"]).one()
    consent = database_session.query(BiometricConsent).filter_by(user_id=user.id).one()
    database_session.add(
        FaceEnrollment(
            user_id=user.id,
            consent_id=consent.id,
            status=EnrollmentStatus.ACTIVE,
            embedding_backend="sface",
            embedding_model="SFace",
            embedding_version="2021dec",
            embedding_dimension=128,
            sample_count=4,
            quality_score=0.85,
            template_ciphertext="encrypted-placeholder",
            template_sha256="a" * 64,
            details={"raw_images_stored": False},
        )
    )
    database_session.commit()
    session = client.post("/api/v1/proctoring/sessions", json={}, headers=headers).json()
    withdrawn = client.post("/api/v1/proctoring/consent", json={"granted": False}, headers=headers)
    assert withdrawn.status_code == 200
    assert withdrawn.json()["granted"] is False
    assert (
        client.get(f"/api/v1/proctoring/sessions/{session['id']}").json()["status"] == "terminated"
    )
    assert client.get("/api/v1/proctoring/enrollment").json()["enrolled"] is False


def test_frame_endpoint_rejects_bad_frame_and_does_not_count_it(
    client, csrf_headers, student_payload
):
    headers = sign_in_student(client, csrf_headers, student_payload)
    client.post("/api/v1/proctoring/consent", json={"granted": True}, headers=headers)
    session = client.post("/api/v1/proctoring/sessions", json={}, headers=headers).json()
    response = client.post(
        f"/api/v1/proctoring/sessions/{session['id']}/frames",
        json={"frame": "not-base64"},
        headers=headers,
    )
    assert response.status_code == 422
    detail = client.get(f"/api/v1/proctoring/sessions/{session['id']}").json()
    assert detail["frame_count"] == 0
