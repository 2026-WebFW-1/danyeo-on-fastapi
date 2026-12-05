from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app


def test_세션_쿠키가_없으면_사진_캐시를_검증하지_않는다():
    # given
    with TestClient(app) as client:
        # when
        result = client.get("/photos", headers={"If-None-Match": "*"})

    # then
    assert result.status_code == 401
    assert result.json()["code"] == "UNAUTHENTICATED"
    assert "etag" not in result.headers


@pytest.fixture
def account():
    clients = []

    def create():
        client = TestClient(app, base_url="https://testserver")
        email = f"photos-{uuid4()}@example.com"
        clients.append((client, email))
        credentials = {"email": email, "password": "photos-test-password"}
        assert client.post("/auth/signup", json=credentials).status_code == 204
        login = client.post("/auth/login", json=credentials)
        assert login.status_code == 200
        return client, login.json()["id"]

    yield create
    with psycopg.connect(settings.database_url) as conn:
        for client, email in clients:
            client.close()
            conn.execute("delete from users where email = %s", (email,))


@pytest.mark.db
def test_사진_없는_계정은_다른_계정의_빈_목록을_재사용하지_않는다(account):
    # given
    a, _ = account()
    b, _ = account()
    initial = a.get("/photos")

    # when
    result = b.get("/photos", headers={"If-None-Match": initial.headers["etag"]})

    # then
    assert initial.status_code == result.status_code == 200
    assert initial.json() == result.json() == []
    assert initial.headers["etag"] != result.headers["etag"]


@pytest.mark.db
def test_현재_계정의_사진과_실제_이미지_크기만_보인다(account):
    # given
    a, owner = account()
    _, other = account()
    with psycopg.connect(settings.database_url) as conn:
        conn.execute(
            """
            insert into photos (owner_id, id, file_name, taken_at, utc_offset,
                                uploaded_at, lat, lng, file_key)
            values (%s, 'p1', '봄.jpg', '2026-03-01 12:00', '+09:00',
                    '2026-04-01 01:02Z', 37.5, 127.0, 'public:봄.jpg'),
                   (%s, 'p1', '다른.jpg', null, null, now(), null, null, null)
            """,
            (owner, other),
        )
        conn.execute(
            """
            insert into photo_images values (%s, 'p1', 'thumb'), (%s, 'p1', 'full')
            """,
            (owner, other),
        )

    # when
    result = a.get("/photos", headers={"X-User-Id": owner})

    # then
    assert result.status_code == 200
    assert result.json() == [
        {
            "id": "p1",
            "ownerId": owner,
            "fileName": "봄.jpg",
            "fileKey": "public:봄.jpg",
            "takenAt": "2026-03-01T12:00:00",
            "offset": "+09:00",
            "lat": 37.5,
            "lng": 127.0,
            "uploadedAt": "2026-04-01T01:02:00Z",
            "images": {"thumb": True, "full": False},
        }
    ]


@pytest.mark.db
def test_같은_목록은_304이고_이미지가_생기면_새_목록을_받는다(account):
    # given
    client, owner = account()
    with psycopg.connect(settings.database_url) as conn:
        conn.execute(
            "insert into photos (owner_id, id, file_name) values (%s, 'p1', 'a')", (owner,)
        )
    original = client.get("/photos")
    headers = {"If-None-Match": f'"old", W/{original.headers["etag"]}'}

    # when
    unchanged = client.get("/photos", headers=headers)
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("insert into photo_images values (%s, 'p1', 'full')", (owner,))
    changed = client.get("/photos", headers=headers)

    # then
    assert unchanged.status_code == 304 and unchanged.content == b""
    for key in ("etag", "cache-control", "vary"):
        assert unchanged.headers[key] == original.headers[key]
    assert changed.status_code == 200 and changed.headers["etag"] != original.headers["etag"]
    assert changed.json()[0]["images"] == {"full": True, "thumb": False}


@pytest.mark.db
def test_요청_시작_계정이_현재_세션과_다르면_목록을_반환하지_않는다(account):
    # given
    client, _ = account()

    # when
    response = client.get("/photos", headers={"X-User-Id": str(uuid4()), "If-None-Match": "*"})

    # then
    assert response.status_code == 409
    assert response.json()["code"] == "SESSION_USER_CHANGED"
    assert "etag" not in response.headers


@pytest.mark.db
def test_세션이_만료되면_이전_ETag를_보내도_로그인이_필요하다(account):
    # given
    client, owner = account()
    original = client.get("/photos")
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("update sessions set expires_at = now() where user_id = %s", (owner,))

    # when
    result = client.get("/photos", headers={"If-None-Match": original.headers["etag"]})

    # then
    assert result.status_code == 401
    assert result.json()["code"] == "UNAUTHENTICATED"


@pytest.mark.db
def test_DB_장애는_503이고_복구하면_같은_목록을_다시_확인한다(account, monkeypatch):
    # given
    client, _ = account()
    headers = {"If-None-Match": client.get("/photos").headers["etag"]}

    # when
    with monkeypatch.context() as scoped:
        scoped.setattr(settings, "database_url", "postgresql://unused@127.0.0.1:1/unused")
        failed = client.get("/photos", headers=headers)
    recovered = client.get("/photos", headers=headers)

    # then
    assert failed.status_code == 503 and failed.json()["code"] == "DATABASE_UNAVAILABLE"
    assert "etag" not in failed.headers
    assert recovered.status_code == 304
