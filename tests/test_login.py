import hashlib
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
    email = f"Login-{uuid4()}@example.com"
    payload = {"email": email, "password": "login-test-password"}
    assert client.post("/api/auth/signup", json=payload).status_code == 204
    yield payload
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("delete from users where email = %s", (email,))


def stored_sessions(email):
    with psycopg.connect(settings.database_url) as conn:
        return conn.execute(
            """
            select token_hash, user_id, expires_at > now()
            from sessions join users on users.id = sessions.user_id
            where email = %s
            """,
            (email,),
        ).fetchall()


@pytest.mark.db
def test_이름이_없는_계정은_저장된_이메일_앞부분과_만료가_있는_세션을_받는다(client, account):
    # given
    payload = {**account, "email": account["email"].upper()}

    # when
    result = client.post("/api/auth/login", json=payload, headers={"Origin": "https://testserver"})

    # then
    assert result.status_code == 200
    [(token_hash, user_id, active)] = stored_sessions(account["email"])
    assert result.json() == {"id": str(user_id), "name": account["email"].split("@")[0]}
    assert active and token_hash == hashlib.sha256(result.cookies["session"].encode()).digest()
    cookie = result.headers["set-cookie"].lower().split("; ")
    assert {
        "httponly",
        "secure",
        "samesite=lax",
        "path=/",
        f"max-age={settings.session_ttl_seconds}",
    } <= set(cookie)
    assert result.headers["cache-control"] == "no-store"


@pytest.mark.db
def test_다시_로그인하면_현재_브라우저의_세션만_교체한다(client, account):
    # given
    with TestClient(app, base_url="https://testserver") as other:
        other_token = other.post("/auth/login", json=account).cookies["session"]
    first = client.post("/api/auth/login", json=account).cookies["session"]

    # when
    second = client.post("/api/auth/login", json=account).cookies["session"]

    # then
    assert first != second
    assert {row[0] for row in stored_sessions(account["email"])} == {
        hashlib.sha256(token.encode()).digest() for token in (other_token, second)
    }


@pytest.mark.db
def test_틀린_비밀번호와_미가입_이메일은_같은_401을_반환하고_세션을_발급하지_않는다(
    client, account
):
    # given
    invalid = {**account, "password": "wrong"}
    unknown = {**account, "email": f"unknown-{uuid4()}@example.com"}

    # when
    wrong_password = client.post("/api/auth/login", json=invalid)
    unknown_user = client.post("/api/auth/login", json=unknown)

    # then
    assert wrong_password.status_code == unknown_user.status_code == 401
    assert wrong_password.json() == unknown_user.json()
    assert wrong_password.json()["code"] == "INVALID_CREDENTIALS"
    assert all("set-cookie" not in result.headers for result in (wrong_password, unknown_user))
    assert stored_sessions(account["email"]) == []


@pytest.mark.db
def test_세션을_쓸_수_없으면_503을_반환하고_현재_세션을_보존한다(client, account, monkeypatch):
    # given
    assert client.post("/api/auth/login", json=account).status_code == 200
    sessions = stored_sessions(account["email"])
    read_only = make_conninfo(settings.database_url, options="-c default_transaction_read_only=on")
    monkeypatch.setattr(settings, "database_url", read_only)

    # when
    result = client.post("/api/auth/login", json=account)

    # then
    assert result.status_code == 503 and result.json()["code"] == "DATABASE_UNAVAILABLE"
    assert "set-cookie" not in result.headers
    assert stored_sessions(account["email"]) == sessions


def test_DB에_연결할_수_없으면_로그인_실패와_구분한다(client, monkeypatch):
    # given
    monkeypatch.setattr(settings, "database_url", "postgresql://unused@127.0.0.1:1/unused")

    # when
    result = client.post("/api/auth/login", json={"email": "offline@example.com", "password": "p"})

    # then
    assert result.status_code == 503 and result.json()["code"] == "DATABASE_UNAVAILABLE"
    assert "set-cookie" not in result.headers


def test_다른_출처의_로그인은_거부한다(client):
    # given
    headers = {"origin": "https://other.example"}
    payload = {"email": "login@example.com", "password": "p"}

    # when
    result = client.post("/api/auth/login", json=payload, headers=headers)

    # then
    assert result.status_code == 403 and result.json()["code"] == "ORIGIN_MISMATCH"
    assert "set-cookie" not in result.headers
