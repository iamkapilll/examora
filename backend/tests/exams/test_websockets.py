import pytest
from starlette.websockets import WebSocketDisconnect

from tests.exams.helpers import create_demo_exam, sign_in_admin, sign_in_student


def _login(client, email: str, password: str):
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 200
    return {"X-CSRF-Token": client.cookies.get("csrf_token")}


def _logout(client):
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    return client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})


def test_websocket_owner_role_origin_heartbeat_and_admin_snapshot(
    client, database_session, csrf_headers
):
    student_id, student_headers = sign_in_student(client, csrf_headers)
    client.post("/api/v1/auth/logout", headers=student_headers)
    client.get("/api/v1/auth/csrf")
    admin, admin_headers = sign_in_admin(client, database_session, csrf_headers)
    exam_id, _ = create_demo_exam(client, admin_headers, student_id)
    client.post("/api/v1/auth/logout", headers=admin_headers)
    student_headers = _login(
        client, "phase4-student@example.com", "Secure-phase4-student-password-2026"
    )
    attempt = client.post(
        f"/api/v1/exams/{exam_id}/attempts", json={}, headers=student_headers
    ).json()
    attempt_id = attempt["id"]

    with client.websocket_connect(
        f"/ws/v1/exams/attempts/{attempt_id}", headers={"origin": "http://localhost:3001"}
    ) as websocket:
        connected = websocket.receive_json()
        assert connected["type"] == "connected"
        assert connected["attempt_id"] == attempt_id
        websocket.send_json({"type": "heartbeat"})
        assert websocket.receive_json()["type"] == "heartbeat_ack"
        websocket.send_json({"type": "sync"})
        assert websocket.receive_json()["type"] == "connected"
        websocket.send_json({"type": "unsupported"})
        assert websocket.receive_json()["type"] == "error"

    with pytest.raises(WebSocketDisconnect) as student_admin_socket:
        with client.websocket_connect(
            f"/ws/v1/admin/exams/{exam_id}/monitoring",
            headers={"origin": "http://localhost:3001"},
        ):
            pass
    assert student_admin_socket.value.code == 4403

    other_registration = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Other Student",
            "email": "phase4-socket-other@example.com",
            "password": "Secure-phase4-other-password-2026",
        },
        headers={"X-CSRF-Token": client.cookies.get("csrf_token")},
    )
    assert other_registration.status_code == 201
    _logout(client)
    _login(client, "phase4-socket-other@example.com", "Secure-phase4-other-password-2026")
    with pytest.raises(WebSocketDisconnect) as non_owner_socket:
        with client.websocket_connect(
            f"/ws/v1/exams/attempts/{attempt_id}",
            headers={"origin": "http://localhost:3001"},
        ):
            pass
    assert non_owner_socket.value.code == 4404

    _logout(client)
    _login(client, admin.email, "Secure-phase4-admin-password-2026")
    with client.websocket_connect(
        f"/ws/v1/admin/exams/{exam_id}/monitoring",
        headers={"origin": "http://localhost:3001"},
    ) as websocket:
        snapshot = websocket.receive_json()
        assert snapshot["type"] == "monitoring_snapshot"
        assert snapshot["data"]["active_attempt_count"] == 1
        assert snapshot["data"]["students"][0]["student_name"] == "Phase 4 Student"

    with pytest.raises(WebSocketDisconnect) as origin_socket:
        with client.websocket_connect(
            f"/ws/v1/admin/exams/{exam_id}/monitoring",
            headers={"origin": "https://untrusted.example"},
        ):
            pass
    assert origin_socket.value.code == 4403


def test_attempt_proctoring_observation_reaches_admin_socket(
    client, database_session, csrf_headers
):
    student_id, student_headers = sign_in_student(client, csrf_headers)
    client.post("/api/v1/auth/logout", headers=student_headers)
    client.get("/api/v1/auth/csrf")
    admin, admin_headers = sign_in_admin(client, database_session, csrf_headers)
    exam_id, _ = create_demo_exam(client, admin_headers, student_id, proctoring=True)
    client.post("/api/v1/auth/logout", headers=admin_headers)
    student_headers = _login(
        client, "phase4-student@example.com", "Secure-phase4-student-password-2026"
    )
    consent = client.post(
        "/api/v1/proctoring/consent",
        json={"granted": True, "policy_version": "2026-11"},
        headers=student_headers,
    )
    assert consent.status_code == 200
    attempt = client.post(
        f"/api/v1/exams/{exam_id}/attempts",
        json={"proctoring_ready": True},
        headers=student_headers,
    ).json()
    session_id = attempt["proctoring_session_id"]
    client.post("/api/v1/auth/logout", headers=student_headers)
    admin_headers = _login(client, admin.email, "Secure-phase4-admin-password-2026")

    with client.websocket_connect(
        f"/ws/v1/admin/exams/{exam_id}/monitoring",
        headers={"origin": "http://localhost:3001"},
    ) as websocket:
        assert websocket.receive_json()["type"] == "monitoring_snapshot"
        client.post("/api/v1/auth/logout", headers=admin_headers)
        student_headers = _login(
            client, "phase4-student@example.com", "Secure-phase4-student-password-2026"
        )
        response = client.post(
            f"/api/v1/proctoring/sessions/{session_id}/events/browser",
            json={"event_type": "tab_hidden"},
            headers=student_headers,
        )
        assert response.status_code == 200
        event_message = websocket.receive_json()
        assert event_message["type"] == "proctoring_event"
        assert event_message["event"]["event_type"] == "tab_hidden"

