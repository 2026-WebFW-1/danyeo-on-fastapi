from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import make_conninfo

from app.config import settings
from app.main import app


@pytest.fixture
def client():
    with TestClient(app, base_url="https://testserver", root_path="/api") as http:
        yield http


@pytest.fixture
def account(client):
    credentials = {"email": f"logout-{uuid4()}@example.com", "password": "logout-test-password"}
    assert client.post("/api/auth/signup", json=credentials).status_code == 204
    yield credentials
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("delete from users where email = %s", (credentials["email"],))


@pytest.mark.db
def test_현재_기기에서_두_번_로그아웃해도_다른_기기는_유지된다(client, account):
    login = client.post("/api/auth/login", json=account)
    assert login.status_code == 200
    with TestClient(app, base_url="https://testserver", root_path="/api") as other:
        assert other.post("/api/auth/login", json=account).status_code == 200

        for _ in range(2):
            result = client.post("/api/auth/logout")
            assert result.status_code == 204 and result.content == b""
            assert "set-cookie" not in result.headers
            assert result.headers["cache-control"] == "no-store"

        assert client.get("/api/me").status_code == 401
        restored = other.get("/api/me")
        assert restored.status_code == 200 and restored.json() == login.json()


@pytest.mark.db
def test_이전_계정의_로그아웃을_재시도해도_새_계정의_세션이_유지된다(client, account):
    first = client.post("/api/auth/login", json=account)
    assert first.status_code == 200
    original_headers = {"X-User-Id": first.json()["id"]}
    assert client.post("/api/auth/logout", headers=original_headers).status_code == 204
    second = {**account, "email": f"next-{uuid4()}@example.com"}
    assert client.post("/api/auth/signup", json=second).status_code == 204
    try:
        login = client.post("/api/auth/login", json=second)
        assert login.status_code == 200
        retry = client.post("/api/auth/logout", headers=original_headers)

        assert retry.status_code == 409 and retry.json()["code"] == "SESSION_USER_CHANGED"
        assert "set-cookie" not in retry.headers
        assert client.get("/api/me").json() == login.json()
    finally:
        with psycopg.connect(settings.database_url) as conn:
            conn.execute("delete from users where email = %s", (second["email"],))


@pytest.mark.db
def test_DB가_세션_폐기를_거부하면_복구_후_같은_세션으로_재시도한다(client, account, monkeypatch):
    login = client.post("/api/auth/login", json=account)
    assert login.status_code == 200
    headers = {"X-User-Id": login.json()["id"]}
    read_only = make_conninfo(settings.database_url, options="-c default_transaction_read_only=on")
    with monkeypatch.context() as scoped:
        scoped.setattr(settings, "database_url", read_only)
        failure = client.post("/api/auth/logout", headers=headers)

    assert failure.status_code == 503 and failure.json()["code"] == "DATABASE_UNAVAILABLE"
    assert "set-cookie" not in failure.headers
    assert client.get("/api/me").json() == login.json()
    assert client.post("/api/auth/logout", headers=headers).status_code == 204
    assert client.get("/api/me").status_code == 401


@pytest.mark.db
def test_이미_만료된_세션은_로그아웃을_마칠_수_있다(client, account):
    login = client.post("/api/auth/login", json=account)
    assert login.status_code == 200
    with psycopg.connect(settings.database_url) as conn:
        conn.execute(
            "update sessions set expires_at = now() where user_id = %s", (login.json()["id"],)
        )

    result = client.post("/api/auth/logout")

    assert result.status_code == 204 and "set-cookie" not in result.headers


def test_쿠키가_없으면_DB_없이_종료한다(client, monkeypatch):
    monkeypatch.setattr(settings, "database_url", "postgresql://unused@127.0.0.1:1/unused")
    result = client.post("/api/auth/logout")
    assert result.status_code == 204 and "set-cookie" not in result.headers


def test_다른_출처의_로그아웃을_거부한다(client):
    result = client.post("/api/auth/logout", headers={"Origin": "https://other.example"})
    assert result.status_code == 403 and result.json()["code"] == "ORIGIN_MISMATCH"
