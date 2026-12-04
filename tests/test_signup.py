from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import psycopg
import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from psycopg.conninfo import make_conninfo

from app.config import settings
from app.main import app


@pytest.fixture
def client():
    with TestClient(app, base_url="https://testserver", root_path="/api") as http:
        yield http


@pytest.fixture
def account():
    email = f"signup-{uuid4()}@example.com"
    yield {"email": email, "password": "only-for-this-test", "name": "서진"}
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("delete from users where lower(email) = lower(%s)", (email,))


def stored_accounts(email):
    with psycopg.connect(settings.database_url) as conn:
        return conn.execute(
            "select id, name, password_hash from users where lower(email) = lower(%s)", (email,)
        ).fetchall()


@pytest.mark.db
def test_하위_경로에서_가입하면_계정과_이름을_저장하고_세션을_발급하지_않는다(client, account):
    # given
    headers = {"Origin": "https://testserver"}

    # when
    result = client.post("/api/auth/signup", json=account, headers=headers)

    # then
    assert result.status_code == 204 and result.content == b""
    assert "set-cookie" not in result.headers
    assert result.headers["cache-control"] == "no-store"
    [(_, name, password_hash)] = stored_accounts(account["email"])
    assert name == account["name"]
    assert PasswordHasher().verify(password_hash, account["password"])


@pytest.mark.db
def test_가입을_다시_보내도_최초_비밀번호와_이름이_유지된다(client, account):
    # given
    assert client.post("/api/auth/signup", json=account).status_code == 204
    original = stored_accounts(account["email"])
    duplicate = {
        "email": account["email"].upper(),
        "password": "another-password",
        "name": "다른 이름",
    }

    # when
    result = client.post("/api/auth/signup", json=duplicate)

    # then
    assert result.status_code == 204 and result.content == b""
    assert "set-cookie" not in result.headers
    assert len(original) == 1
    assert stored_accounts(account["email"]) == original


@pytest.mark.db
def test_같은_이메일로_동시에_가입해도_계정은_하나다(account):
    # given
    start = Barrier(2)

    def register():
        with TestClient(app) as http:
            start.wait(timeout=10)
            return http.post("/auth/signup", json=account).status_code

    # when
    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [pool.submit(register) for _ in range(2)]
        statuses = [request.result() for request in requests]

    # then
    assert statuses == [204, 204]
    assert len(stored_accounts(account["email"])) == 1


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("email", "invalid"),
        ("email", None),
        ("password", None),
        ("password", "abc12"),
        ("password", "p" * 129),
        ("name", "가" * 101),
        ("name", "이름\x00"),
    ],
)
def test_잘못된_입력은_값을_되돌려주지_않고_해당_필드를_알린다(client, field, value):
    # given
    payload = {"email": "input@example.com", "password": "test-password-123", field: value}
    if value is None:
        del payload[field]

    # when
    result = client.post("/api/auth/signup", json=payload)

    # then
    assert result.status_code == 422
    error = result.json()
    assert error["code"] == "VALIDATION_FAILED"
    [detail] = error["errors"]
    assert detail["field"] == ["body", field]
    assert set(detail) == {"field", "reason"}
    assert payload.get("password", "test-password-123") not in result.text


def test_DB에_연결할_수_없으면_재시도할_수_있는_오류를_준다(client, monkeypatch):
    # given
    monkeypatch.setattr(settings, "database_url", "postgresql://unused@127.0.0.1:1/unused")
    account = {"email": "offline@example.com", "password": "test-password-123"}

    # when
    result = client.post("/api/auth/signup", json=account)

    # then
    assert result.status_code == 503
    assert result.json()["code"] == "DATABASE_UNAVAILABLE"


@pytest.mark.db
def test_DB가_쓰기를_거부하면_아무것도_남지_않고_복구_후_다시_가입할_수_있다(
    client, account, monkeypatch
):
    # given
    read_only = make_conninfo(settings.database_url, options="-c default_transaction_read_only=on")
    payload = {"email": account["email"], "password": account["password"]}

    # when
    with monkeypatch.context() as scope:
        scope.setattr(settings, "database_url", read_only)
        failed = client.post("/api/auth/signup", json=payload)

    # then
    assert failed.status_code == 503 and failed.json()["code"] == "DATABASE_UNAVAILABLE"
    assert stored_accounts(account["email"]) == []
    assert client.post("/api/auth/signup", json=payload).status_code == 204
    [(_, name, _)] = stored_accounts(account["email"])
    assert name is None
