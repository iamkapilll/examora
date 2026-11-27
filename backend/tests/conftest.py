# ruff: noqa: E402 - environment variables must be set before importing the app.
import os
import tempfile
from pathlib import Path

os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ["JWT_SECRET_KEY"] = "isolated-test-key-that-is-at-least-thirty-two-characters"
os.environ["COOKIE_SECURE"] = "false"

# Keep ML tests away from real local datasets, model files, and reports.
ML_TEST_ROOT = Path(tempfile.mkdtemp(prefix="examora-ml-tests-"))
os.environ["ML_DATA_DIR"] = str(ML_TEST_ROOT / "data")
os.environ["ML_ARTIFACTS_DIR"] = str(ML_TEST_ROOT / "artifacts")
os.environ["ML_EMBEDDING_BACKEND"] = "synthetic"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models  # noqa: F401 - register every table before create_all
from app.db.base import Base
from app.db.session import get_db
from app.main import app


@pytest.fixture
def database_session():
    test_engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(test_engine)
    test_session = sessionmaker(bind=test_engine, autoflush=False, autocommit=False)

    database = test_session()
    yield database
    database.close()
    test_engine.dispose()


@pytest.fixture
def client(database_session):
    def override_get_db():
        yield database_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def csrf_headers(client):
    response = client.get("/api/v1/auth/csrf")
    assert response.status_code == 200
    return {"X-CSRF-Token": response.json()["csrf_token"]}


@pytest.fixture
def student_payload():
    return {
        "full_name": "Avery Student",
        "email": "avery@example.com",
        "password": "Secure-test-password-2026",
    }
