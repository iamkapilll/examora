"""Admin authorization and ML metadata endpoint tests."""

from __future__ import annotations

from uuid import uuid4

from app.models.ml_model import MLModel, MLModelStatus


def _make_model(database_session, *, evaluation=None, name="test-model"):
    row = MLModel(
        name=name,
        version="1.0.1",
        algorithm="knn",
        status=MLModelStatus.EVALUATED if evaluation else MLModelStatus.TRAINED,
        artifact_path=f"models/{name}.joblib",
        artifact_sha256="a" * 64,
        artifact_size_bytes=1234,
        embedding_backend="synthetic",
        embedding_model="examora-synthetic-descriptor",
        embedding_dimension=16,
        dataset_version="synthetic-v1",
        training_sample_count=60,
        feature_dimension=16,
        hyperparameters={"n_neighbors": 5},
        metrics={"validation": {"accuracy": 0.75}},
        evaluation=evaluation,
        training_metadata={"seed": 42},
        notes="Synthetic fixture.",
    )
    database_session.add(row)
    database_session.commit()
    database_session.refresh(row)
    return row


def test_ml_status_requires_authentication(client):
    response = client.get("/api/v1/ml/status")
    assert response.status_code == 401


def test_student_cannot_read_ml_status(client, csrf_headers, student_payload):
    assert (
        client.post("/api/v1/auth/register", json=student_payload, headers=csrf_headers).status_code
        == 201
    )
    login_headers = {"X-CSRF-Token": client.cookies.get("csrf_token")}
    assert (
        client.post(
            "/api/v1/auth/login",
            json={
                "email": student_payload["email"],
                "password": student_payload["password"],
            },
            headers=login_headers,
        ).status_code
        == 200
    )
    assert client.get("/api/v1/ml/status").status_code == 403
    assert client.get("/api/v1/ml/models").status_code == 403


def test_admin_status_reports_real_local_capabilities(admin_client):
    response = admin_client.get("/api/v1/ml/status")
    assert response.status_code == 200
    payload = response.json()
    assert payload["phase"] == "2"
    assert len(payload["algorithms"]) == 4
    assert payload["embedding"]["effective_backend"] == "synthetic"
    assert "data_dir" not in payload["dataset"]
    assert payload["model_count"] == 0
    assert payload["warnings"]


def test_admin_model_list_and_detail(admin_client, database_session):
    row = _make_model(
        database_session,
        evaluation={"test": {"accuracy": 0.8}, "notes": ["measured"]},
    )
    listing = admin_client.get("/api/v1/ml/models")
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert listing.json()["models"][0]["algorithm"] == "knn"

    detail = admin_client.get(f"/api/v1/ml/models/{row.id}")
    assert detail.status_code == 200
    assert detail.json()["hyperparameters"] == {"n_neighbors": 5}
    assert detail.json()["evaluation_available"] is True


def test_admin_evaluation_endpoint_returns_stored_metrics(admin_client, database_session):
    row = _make_model(database_session, evaluation={"test": {"accuracy": 0.8}})
    response = admin_client.get(f"/api/v1/ml/models/{row.id}/evaluation")
    assert response.status_code == 200
    assert response.json()["evaluation"]["test"]["accuracy"] == 0.8
    assert response.json()["model_id"] == str(row.id)


def test_evaluation_endpoint_is_honest_when_missing(admin_client, database_session):
    row = _make_model(database_session, evaluation=None, name="unevaluated")
    response = admin_client.get(f"/api/v1/ml/models/{row.id}/evaluation")
    assert response.status_code == 404
    assert "No evaluation" in response.json()["detail"]


def test_unknown_model_and_invalid_inputs(admin_client):
    missing = uuid4()
    assert admin_client.get(f"/api/v1/ml/models/{missing}").status_code == 404
    assert admin_client.get(f"/api/v1/ml/models/{missing}/evaluation").status_code == 404
    assert admin_client.get("/api/v1/ml/models?limit=0").status_code == 422
    assert admin_client.get("/api/v1/ml/models/not-a-uuid").status_code == 422
