import hashlib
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
    with TestClient(app, base_url="https://testserver") as http:
        yield http


@pytest.fixture
def email():
    value = f"auth-{uuid4()}@example.com"
    yield value
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("delete from users where lower(email) = lower(%s)", (value,))


@pytest.fixture
def account(email):
    password = "only-for-this-test"
    with psycopg.connect(settings.database_url) as conn:
        user_id = conn.execute(
            "insert into users (email, name, password_hash) values (%s, %s, %s) returning id",
            (email, "서진", PasswordHasher().hash(password)),
        ).fetchone()[0]
    return {"id": str(user_id), "email": email, "password": password}


def login(http, account):
    return http.post(
        "/auth/login", json={"email": account["email"], "password": account["password"]}
    )


@pytest.mark.db
def test_로그인하면_화면용_사용자와_세션_쿠키를_받는다(client, account, monkeypatch):
    # given
    monkeypatch.setattr(settings, "session_cookie_secure", True)

    # when
    response = login(client, account)

    # then
    assert response.status_code == 200
    assert response.json() == {"id": account["id"], "name": "서진"}
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=lax" in cookie
    token_hash = hashlib.sha256(response.cookies["session"].encode()).digest()
    with psycopg.connect(settings.database_url) as conn:
        assert conn.execute(
            "select user_id::text from sessions where token_hash=%s", (token_hash,)
        ).fetchone() == (account["id"],)


@pytest.mark.db
def test_없는_계정과_틀린_비밀번호는_같은_401이다(client, account):
    # given
    bad_password = {**account, "password": "incorrect-password"}
    unknown = {**account, "email": f"absent-{uuid4()}@example.com"}

    # when
    first, second = login(client, bad_password), login(client, unknown)

    # then
    assert first.status_code == second.status_code == 401
    assert first.json() == second.json()
    assert first.json()["code"] == "INVALID_CREDENTIALS"
    assert "set-cookie" not in first.headers and "set-cookie" not in second.headers


def test_로그인_DB가_중단되면_세션을_발급하지_않고_503이다(client, monkeypatch):
    # given
    monkeypatch.setattr(settings, "database_url", "postgresql://unused@127.0.0.1:1/unused")

    # when
    response = client.post("/auth/login", json={"email": "nobody@example.com", "password": "guess"})

    # then
    assert response.status_code == 503
    assert response.json()["code"] == "DATABASE_UNAVAILABLE"
    assert "set-cookie" not in response.headers


@pytest.mark.db
def test_세션_쿠키로_로그인한_사용자를_복원한다(client, account):
    # given
    user = login(client, account).json()

    # when
    response = client.get("/me")

    # then
    assert response.status_code == 200
    assert response.json() == user
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.db
def test_만료된_세션을_복원하지_않는다(client, account):
    # given
    login(client, account)
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("update sessions set expires_at = now() where user_id = %s", (account["id"],))

    # when
    response = client.get("/me")

    # then
    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHENTICATED"


@pytest.mark.db
def test_다시_로그인하면_이전_세션을_교체한다(client, account):
    # given
    old_token = login(client, account).cookies["session"]

    # when
    new_token = login(client, account).cookies["session"]

    # then
    assert old_token != new_token
    with TestClient(app, base_url="https://testserver") as previous:
        previous.cookies.set("session", old_token)
        assert previous.get("/me").status_code == 401
    assert client.get("/me").status_code == 200


@pytest.mark.db
def test_로그아웃은_현재_세션만_종료한다(client, account):
    # given
    login(client, account)
    with TestClient(app, base_url="https://testserver") as other_device:
        login(other_device, account)

        # when
        response = client.post("/auth/logout", headers={"X-User-Id": account["id"]})

        # then
        assert response.status_code == 204 and response.content == b""
        assert client.get("/me").status_code == 401
        assert other_device.get("/me").status_code == 200
        assert client.post("/auth/logout").status_code == 204


@pytest.mark.db
def test_이전_계정의_로그아웃은_새_세션을_종료하지_않는다(client, account):
    # given
    login(client, account)

    # when
    response = client.post("/auth/logout", headers={"X-User-Id": str(uuid4())})

    # then
    assert response.status_code == 409
    assert response.json()["code"] == "SESSION_USER_CHANGED"
    assert "set-cookie" not in response.headers
    assert client.get("/me").json()["id"] == account["id"]


@pytest.mark.db
def test_늦게_받은_로그아웃_응답이_새_로그인_쿠키를_지우지_않는다(client, account):
    # given
    login(client, account)
    delayed_logout = client.post("/auth/logout")
    next_email = "next-" + account["email"]
    credentials = {"email": next_email, "password": "next-users-password"}
    try:
        assert client.post("/auth/signup", json=credentials).status_code == 204
        next_user = login(client, credentials).json()

        # when
        client.cookies.extract_cookies(delayed_logout)

        # then
        assert "set-cookie" not in delayed_logout.headers
        assert client.get("/me").json() == next_user
        assert next_user["id"] != account["id"]
    finally:
        with psycopg.connect(settings.database_url) as conn:
            conn.execute("delete from users where email = %s", (next_email,))


@pytest.mark.db
def test_가입_후_별도로_로그인하고_이름이_없으면_이메일_앞부분을_표시한다(client, email):
    # given
    payload = {"email": email, "password": "signup-password", "name": "  "}

    # when
    response = client.post("/auth/signup", json=payload)

    # then
    assert response.status_code == 204 and response.content == b""
    assert "set-cookie" not in response.headers
    assert client.get("/me").status_code == 401
    user = login(client, payload).json()
    assert user["name"] == email.split("@")[0]
    assert client.get("/me").json() == user


@pytest.mark.db
def test_중복_가입해도_이름과_비밀번호를_바꾸지_않는다(client, account):
    # given
    duplicate = {
        "email": account["email"].upper(),
        "password": "replacement-password",
        "name": "다른 이름",
    }

    # when
    response = client.post("/auth/signup", json=duplicate)

    # then
    assert response.status_code == 204 and response.content == b""
    assert login(client, duplicate).status_code == 401
    assert login(client, account).json() == {"id": account["id"], "name": "서진"}


@pytest.mark.db
def test_동시에_가입해도_계정은_하나만_생긴다(email):
    # given
    both_ready = Barrier(2)

    def signup():
        with TestClient(app, base_url="https://testserver") as http:
            both_ready.wait(timeout=10)
            return http.post(
                "/auth/signup", json={"email": email, "password": "same-signup-password"}
            ).status_code

    # when
    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [pool.submit(signup) for _ in range(2)]
        statuses = [request.result() for request in requests]

    # then
    assert statuses == [204, 204]
    with psycopg.connect(settings.database_url) as conn:
        assert conn.execute("select count(*) from users where email=%s", (email,)).fetchone() == (
            1,
        )


@pytest.mark.db
@pytest.mark.parametrize("password", ["too-short", "a" * 129])
def test_가입_비밀번호_길이_오류에서_원문이_노출되지_않는다(client, email, password):
    # given
    payload = {"email": email, "password": password}

    # when
    response = client.post("/auth/signup", json=payload)

    # then
    assert response.status_code == 422
    assert password not in response.text
    assert response.json()["code"] == "VALIDATION_FAILED"


@pytest.mark.db
def test_가입_필수값과_표시_이름을_검사하고_계정을_만들지_않는다(client, email):
    # given
    valid = {"email": email, "password": "only-for-this-test"}
    invalid_inputs = [
        ({"email": email}, "password"),
        ({"password": valid["password"]}, "email"),
        ({**valid, "email": "invalid"}, "email"),
        ({**valid, "name": "가" * 101}, "name"),
        ({**valid, "name": "이름\x00"}, "name"),
    ]
    for payload, field in invalid_inputs:
        # when
        response = client.post("/auth/signup", json=payload)
        # then
        assert response.status_code == 422
        assert response.json()["errors"][0]["field"] == ["body", field]
        assert valid["password"] not in response.text

    with psycopg.connect(settings.database_url) as conn:
        assert conn.execute("select count(*) from users where email = %s", (email,)).fetchone() == (
            0,
        )


def test_가입_DB에_연결할_수_없으면_503이다(client, monkeypatch):
    # given
    monkeypatch.setattr(settings, "database_url", "postgresql://unused@127.0.0.1:1/unused")
    # when
    response = client.post(
        "/auth/signup", json={"email": "offline@example.com", "password": "only-for-this-test"}
    )
    # then
    assert response.status_code == 503
    assert response.json()["code"] == "DATABASE_UNAVAILABLE"
    assert "set-cookie" not in response.headers


@pytest.mark.db
def test_DB가_가입_쓰기를_거부하면_계정이_남지_않고_복구_후_재시도할_수_있다(email, monkeypatch):
    # given
    writable_dsn = settings.database_url
    read_only_dsn = make_conninfo(writable_dsn, options="-c default_transaction_read_only=on")
    payload = {"email": email, "password": "only-for-this-test", "name": "서진"}
    with TestClient(app, base_url="https://testserver", raise_server_exceptions=False) as http:
        with monkeypatch.context() as scope:
            scope.setattr(settings, "database_url", read_only_dsn)
            # when
            failed = http.post("/auth/signup", json=payload)
        # then
        assert failed.status_code == 503
        assert failed.json()["code"] == "DATABASE_UNAVAILABLE"
        assert "set-cookie" not in failed.headers
        with psycopg.connect(writable_dsn) as conn:
            assert (
                conn.execute("select id from users where email = %s", (email,)).fetchone() is None
            )

        assert http.post("/auth/signup", json=payload).status_code == 204
        assert login(http, payload).json()["name"] == "서진"


@pytest.mark.db
def test_API를_하위_경로에_배치해도_같은_출처에서_가입한다(email):
    # given
    with TestClient(app, base_url="https://testserver", root_path="/api") as http:
        # when
        response = http.post(
            "/api/auth/signup",
            headers={"Origin": "https://testserver"},
            json={"email": email, "password": "mount-test-password"},
        )
        # then
        assert response.status_code == 204


def test_인증_API_문서가_공통_입력_오류와_세션_없음을_설명한다(client):
    # given
    schema = client.get("/openapi.json").json()
    # when
    for path, method in (
        ("/auth/login", "post"),
        ("/auth/signup", "post"),
        ("/auth/logout", "post"),
        ("/me", "get"),
    ):
        error = schema["paths"][path][method]["responses"]["422"]["content"]["application/json"]
        model = error["schema"]["$ref"].rsplit("/", 1)[1]
        # then
        assert set(schema["components"]["schemas"][model]["required"]) == {
            "code",
            "message",
            "errors",
        }
    assert "401" in schema["paths"]["/me"]["get"]["responses"]
