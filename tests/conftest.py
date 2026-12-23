"""The API tests use the real PostgreSQL and Redis from docker-compose.test.yml."""
import os

os.environ.setdefault("ADMIN_KEY", "test-admin-key")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

ADMIN = {"X-Admin-Key": os.environ["ADMIN_KEY"]}


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as test_client:  # "with" runs the startup: tables and sample questions
        yield test_client


@pytest.fixture
def room(client):
    """A new DevOps room for friends."""
    response = client.post("/api/rooms", json={"category": "DevOps"})
    assert response.status_code == 201
    return response.json()["code"]


def join(client, code, name):
    response = client.post(f"/api/rooms/{code}/join", json={"name": name})
    assert response.status_code == 201, response.text
    return {"X-Player-Token": response.json()["token"]}
