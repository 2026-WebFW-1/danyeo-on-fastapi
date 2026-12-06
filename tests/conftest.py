from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app


@pytest.fixture
def account():
    clients = []

    def create():
        client = TestClient(app, base_url="https://testserver")
        email = f"account-{uuid4()}@example.com"
        clients.append((client, email))
        credentials = {"email": email, "password": "account-test-password"}
        assert client.post("/auth/signup", json=credentials).status_code == 204
        login = client.post("/auth/login", json=credentials)
        assert login.status_code == 200
        return client, login.json()["id"]

    yield create
    with psycopg.connect(settings.database_url) as conn:
        for client, email in clients:
            client.close()
            conn.execute("delete from users where email = %s", (email,))
