from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app


@pytest.fixture
def client():
    with TestClient(app, base_url="https://testserver", root_path="/api") as http:
        yield http


@pytest.fixture
def credentials():
    email = f"session-{uuid4()}@example.com"
    yield {"email": email, "password": "session-test-password"}
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("delete from users where email = %s", (email,))


@pytest.mark.db
@pytest.mark.parametrize("name", ["서진", None])
def test_현재_세션으로_로그인한_계정의_ID와_표시_이름을_복원한다(client, credentials, name):
    # given
    assert client.post("/api/auth/signup", json={**credentials, "name": name}).status_code == 204
    login = client.post("/api/auth/login", json=credentials)
    assert login.status_code == 200

    # when
    result = client.get("/api/me")

    # then
    assert result.status_code == 200
    assert result.json() == login.json()
    assert result.json()["name"] == (name or credentials["email"].split("@")[0])
    assert set(result.json()) == {"id", "name"}
    assert result.headers["cache-control"] == "no-store"
    assert "set-cookie" not in result.headers


def test_쿠키가_없으면_DB에_연결할_수_없어도_401이다(client, monkeypatch):
    # given
    monkeypatch.setattr(settings, "database_url", "postgresql://unused@127.0.0.1:1/unused")

    # when
    result = client.get("/api/me")

    # then
    assert result.status_code == 401
    assert result.json()["code"] == "UNAUTHENTICATED"


@pytest.mark.db
def test_DB에_없는_세션은_401이다(client):
    # given
    client.cookies.set("session", str(uuid4()))

    # when
    result = client.get("/api/me")

    # then
    assert result.status_code == 401
    assert result.json()["code"] == "UNAUTHENTICATED"


@pytest.mark.db
def test_같은_쿠키로_DB_장애에서_복구한_뒤_만료되면_로그인이_필요하다(
    client, credentials, monkeypatch
):
    # given
    assert client.post("/api/auth/signup", json=credentials).status_code == 204
    login = client.post("/api/auth/login", json=credentials)
    assert login.status_code == 200
    token = client.cookies["session"]

    # when
    with monkeypatch.context() as scoped:
        scoped.setattr(settings, "database_url", "postgresql://unused@127.0.0.1:1/unused")
        unavailable = client.get("/api/me")
    recovered = client.get("/api/me")
    with psycopg.connect(settings.database_url) as conn:
        conn.execute(
            "update sessions set expires_at = now() where user_id = %s", (login.json()["id"],)
        )
    expired = client.get("/api/me")

    # then
    assert unavailable.status_code == 503
    assert unavailable.json()["code"] == "DATABASE_UNAVAILABLE"
    assert recovered.status_code == 200 and recovered.json() == login.json()
    assert expired.status_code == 401
    assert expired.json()["code"] == "UNAUTHENTICATED"
    assert client.cookies["session"] == token
