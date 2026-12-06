import hashlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import is_dataclass
from threading import Barrier
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from app.config import settings
from app.main import app
from app.photos.models import Photo as PhotoResponse
from app.photos.models import PhotoCollection as CreatePhotoRequest
from app.photos.models import StoredPhoto
from app.photos.repository import PhotoRepository
from app.photos.service import PhotoService


@pytest.mark.db
@pytest.mark.parametrize("count", [1, 16])
def test_사진과_이미지_상태를_한번에_읽고_연결을_닫은_뒤_응답을_만든다(account, monkeypatch, count):
    _, owner = account()
    queries = []
    execute = psycopg.Cursor.execute

    def count_query(cursor, query, *args, **kwargs):
        queries.append(query)
        return execute(cursor, query, *args, **kwargs)

    with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
        conn.execute(
            "insert into photos(owner_id, id, file_name) "
            "select %s, photo_number::text, photo_number::text "
            "from generate_series(1,%s) as photo_number",
            (owner, count),
        )
        conn.execute("insert into photo_images values (%s, '1', 'full')", (owner,))
        monkeypatch.setattr(psycopg.Cursor, "execute", count_query)
        listing = PhotoService(PhotoRepository(conn, UUID(owner))).list_photos()

    assert len(queries) == 1
    assert len(listing.photos) == count
    assert is_dataclass(listing.photos[0])
    serialized = [PhotoResponse.from_dto(photo).model_dump() for photo in listing.photos]
    assert serialized[0]["images"] == {"full": True, "thumb": False}
    assert len(queries) == 1


@pytest.mark.db
def test_저장_요청을_DTO로_넘기고_커밋한_뒤_항목별_응답을_만든다(account):
    _, owner = account()
    payload = CreatePhotoRequest.model_validate({"photos": [{"id": "p", "fileName": "한글.jpg"}]})
    photos = payload.to_save_inputs()
    assert is_dataclass(photos[0])

    with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
        results = PhotoService(PhotoRepository(conn, UUID(owner))).save_photos(photos, None)

    assert is_dataclass(results[0])
    assert StoredPhoto.from_dto(results[0]).model_dump() == {
        "inputId": "p",
        "status": "created",
        "photoId": "p",
        "missingSizes": [],
    }


@pytest.mark.db
def test_사진_한_장을_지우면_같은_계정의_다른_사진과_다른_계정의_동일_ID가_남는다(account):
    # given
    client, owner = account()
    other_client, other = account()
    with psycopg.connect(settings.database_url) as conn:
        conn.execute(
            "insert into photos(owner_id,id,file_name) values (%s,'..','a'),"
            "(%s,'keep','b'),(%s,'..','c')",
            (owner, owner, other),
        )
        conn.execute(
            "insert into photo_images values (%s,'..','full'),(%s,'..','thumb')",
            (owner, other),
        )
    previous = client.get("/photos").headers["etag"]

    # when
    result = client.delete("/photos", params={"id": ".."}, headers={"X-User-Id": owner})

    # then
    assert result.status_code == 204 and result.content == b""
    refreshed = client.get("/photos", headers={"If-None-Match": previous})
    assert refreshed.status_code == 200
    assert [photo["id"] for photo in refreshed.json()] == ["keep"]
    assert other_client.get("/photos").json()[0]["images"]["thumb"]
    with psycopg.connect(settings.database_url) as conn:
        images = conn.execute("select 1 from photo_images where owner_id = %s", (owner,))
        assert images.fetchone() is None


@pytest.mark.db
def test_삭제_재시도는_없는_사진과_남의_사진을_구별하지_않고_재등록된_사진을_보존한다(account):
    client, _ = account()
    other_client, _ = account()
    payload = {"photos": [{"id": "p", "fileName": "원본.jpg"}]}
    assert client.post("/photos", json=payload).status_code == 200
    uploaded_at = client.get("/photos").json()[0]["uploadedAt"]
    target = {"id": "p", "uploadedAt": uploaded_at}

    foreign = other_client.delete("/photos", params=target)
    assert client.delete("/photos", params=target).status_code == 204
    missing = client.delete("/photos", params=target)
    assert missing.status_code == foreign.status_code == 404
    assert missing.json() == foreign.json()
    assert client.post("/photos", json=payload).status_code == 200
    changed = client.delete("/photos", params=target)
    assert changed.status_code == 412 and changed.json()["code"] == "PHOTO_CHANGED"
    assert client.get("/photos").json()[0]["uploadedAt"] != uploaded_at


@pytest.mark.db
def test_삭제가_거부되면_사진과_이미지_완료_기록을_보존한다(account, monkeypatch):
    client, owner = account()
    assert client.post("/photos", json={"photos": [{"id": "p", "fileName": "p"}]}).is_success
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("insert into photo_images values (%s,'p','thumb')", (owner,))
    before = client.get("/photos").json()
    readonly = psycopg.conninfo.make_conninfo(
        settings.database_url, options="-c default_transaction_read_only=on"
    )
    with monkeypatch.context() as scoped:
        scoped.setattr(settings, "database_url", readonly)
        rejected = client.delete("/photos", params={"id": "p"})
    assert rejected.status_code == 503 and rejected.json()["code"] == "PHOTO_DELETE_REJECTED"
    assert client.get("/photos").json() == before


@pytest.mark.db
def test_삭제를_커밋하지_못하면_503이고_사진이_남는다(account, monkeypatch):
    client, _ = account()
    assert client.post("/photos", json={"photos": [{"id": "p", "fileName": "p"}]}).is_success

    def fail_commit(connection):
        raise psycopg.OperationalError("commit unavailable")

    with monkeypatch.context() as scoped:
        scoped.setattr(psycopg.Connection, "commit", fail_commit)
        result = client.delete("/photos", params={"id": "p"})

    assert result.status_code == 503 and result.json()["code"] == "DATABASE_UNAVAILABLE"
    assert [photo["id"] for photo in client.get("/photos").json()] == ["p"]


@pytest.mark.db
def test_삭제의_인증과_입력_검사가_실패하면_원래_사진이_남는다(account):
    client, _ = account()
    target = {"id": "p"}
    assert client.post("/photos", json={"photos": [{"id": "p", "fileName": "p"}]}).is_success
    for params in [{}, {"id": ""}, [("id", "p"), ("id", "q")], {"id": "\x00"}]:
        assert client.delete("/photos", params=params).status_code == 422
    assert TestClient(app).delete("/photos", params=target).status_code == 401
    wrong_account = client.delete("/photos", params=target, headers={"X-User-Id": str(uuid4())})
    wrong_origin = client.delete("/photos", params=target, headers={"Origin": "https://else.test"})
    assert wrong_account.status_code == 409
    assert wrong_origin.status_code == 403
    assert [photo["id"] for photo in client.get("/photos").json()] == ["p"]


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
    client, _ = account()
    other_client, _ = account()
    initial = client.get("/photos")

    # when
    result = other_client.get("/photos", headers={"If-None-Match": initial.headers["etag"]})

    # then
    assert initial.status_code == result.status_code == 200
    assert initial.json() == result.json() == []
    assert initial.headers["etag"] != result.headers["etag"]


@pytest.mark.db
def test_현재_계정의_사진과_실제_이미지_크기만_보인다(account):
    # given
    client, owner = account()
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
    result = client.get("/photos", headers={"X-User-Id": owner})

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
    digest = hashlib.sha256(UUID(owner).bytes + original.content).hexdigest()
    assert original.headers["etag"] == f'"{digest}"'
    headers = {"If-None-Match": f'"old", W/{original.headers["etag"]}'}

    # when
    unchanged = client.get("/photos", headers=headers)
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("insert into photo_images values (%s, 'p1', 'full')", (owner,))
    changed = client.get("/photos", headers=headers)

    # then
    assert unchanged.status_code == 304 and unchanged.content == b""
    for header_name in ("etag", "cache-control", "vary"):
        assert unchanged.headers[header_name] == original.headers[header_name]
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


@pytest.mark.db
def test_혼합_저장과_응답_유실_재시도에서_신규_수와_원래_ID를_보존한다(account):
    # given
    client, owner = account()
    headers = {"X-User-Id": owner, "X-Upload-Id": str(uuid4())}
    payload = {
        "photos": [
            {"id": "new", "fileName": "봄.jpg", "hasImage": True},
            {"id": "copy", "fileName": "옛날.jpg", "hasImage": True},
            {"id": "used", "fileName": "충돌.jpg"},
            {"id": "another", "fileName": "봄.jpg", "hasImage": True},
        ]
    }
    with psycopg.connect(settings.database_url) as conn:
        conn.execute(
            """
            insert into photos (owner_id,id,file_name,file_key,uploaded_at)
            values (%s,'older','옛날.jpg',%s,'2025-01-01Z'),
                   (%s,'newer','옛날.jpg',null,'2025-02-01Z'),
                   (%s,'used','기존.jpg',null,now())
        """,
            (owner, f"photos:{owner}/older", owner, owner),
        )
        conn.execute("insert into photo_images values (%s,'older','full')", (owner,))

    # when
    first = client.post("/photos", headers=headers, json=payload)
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("insert into photo_images values (%s,'new','thumb')", (owner,))
    retry = client.post("/photos", headers=headers, json=payload)
    other_upload = client.post("/photos", headers={"X-Upload-Id": str(uuid4())}, json=payload)

    # then
    assert first.status_code == retry.status_code == other_upload.status_code == 200
    assert first.json()[0]["missingSizes"] == ["full", "thumb"]
    assert retry.json() == [
        {"inputId": "new", "status": "created", "photoId": "new", "missingSizes": ["full"]},
        {"inputId": "copy", "status": "existing", "photoId": "older", "missingSizes": ["thumb"]},
        {"inputId": "used", "status": "conflict"},
        {"inputId": "another", "status": "existing", "photoId": "new", "missingSizes": ["full"]},
    ]
    assert other_upload.json()[0]["status"] == "existing"
    stored_ids = {photo["id"] for photo in client.get("/photos").json()}
    assert stored_ids == {"older", "newer", "used", "new"}


@pytest.mark.db
def test_다른_계정과_시각은_별개이고_동시_저장의_신규는_한_장이다(account):
    # given
    client, _ = account()
    other_client, _ = account()
    gate = Barrier(2)

    def save(photo_id):
        gate.wait(timeout=10)
        result = client.post("/photos", json={"photos": [{"id": photo_id, "fileName": "밤.jpg"}]})
        assert result.status_code == 200
        return result.json()[0]

    # when
    with ThreadPoolExecutor(max_workers=2) as pool:
        left, right = pool.map(save, ["left", "right"])
    photo_id = left["photoId"]
    separate = other_client.post(
        "/photos", json={"photos": [{"id": photo_id, "fileName": "밤.jpg"}]}
    )
    dated = client.post(
        "/photos",
        json={"photos": [{"id": "timed", "fileName": "밤.jpg", "takenAt": "2026-01-01T11:00:00"}]},
    )

    # then
    assert {left["status"], right["status"]} == {"created", "existing"}
    assert photo_id == right["photoId"]
    assert separate.json()[0]["status"] == dated.json()[0]["status"] == "created"
    assert len(client.get("/photos").json()) == 2


@pytest.mark.db
def test_저장_형식_인증_계정이_맞지_않으면_어떤_항목도_쓰지_않는다(account):
    # given
    client, _ = account()
    photo = {"id": "a", "fileName": "a.jpg"}
    payload = {"photos": [photo]}
    # when
    for invalid_photo in [
        {"id": "b", "fileName": "b.jpg", "lat": 2},
        photo,
        {"id": "b", "fileName": "b.jpg", "takenAt": "2025-01-01T11:00:00Z"},
    ]:
        assert client.post("/photos", json={"photos": [photo, invalid_photo]}).status_code == 422
    wrong_account = client.post("/photos", json=payload, headers={"X-User-Id": str(uuid4())})
    foreign = client.post("/photos", json=payload, headers={"Origin": "https://other.example"})
    anonymous = TestClient(app).post("/photos", json=payload)
    # then
    assert wrong_account.status_code == 409
    assert wrong_account.headers["cache-control"] == "no-store"
    assert foreign.status_code == 403
    assert anonymous.status_code == 401
    assert client.get("/photos").json() == []


@pytest.mark.db
def test_뒤늦게_이미지를_만들면_원래_행으로_복구하고_공개_사진은_보존한다(account):
    # given
    client, owner = account()
    with psycopg.connect(settings.database_url) as conn:
        conn.execute(
            """insert into photos(owner_id,id,file_name,file_key)
               values (%s,'old','old.heic',null),(%s,'demo','demo.jpg','public:demo.jpg')""",
            (owner, owner),
        )
    before = client.get("/photos").json()
    # when
    results = client.post(
        "/photos",
        json={
            "photos": [
                {"id": "copy", "fileName": "old.heic", "hasImage": True},
                {"id": "demo", "fileName": "demo.jpg", "hasImage": True},
            ]
        },
    ).json()
    after = client.get("/photos").json()
    # then
    assert results == [
        {
            "inputId": "copy",
            "status": "existing",
            "photoId": "old",
            "missingSizes": ["full", "thumb"],
        },
        {"inputId": "demo", "status": "existing", "photoId": "demo", "missingSizes": []},
    ]
    assert after == [before[0], {**before[1], "fileKey": f"photos:{owner}/old"}]


@pytest.mark.db
def test_같은_저장_시도의_재전송에서도_뒤늦게_확인한_이미지_경로를_복구한다(account):
    client, owner = account()
    headers = {"X-Upload-Id": str(uuid4())}
    photo = {"id": "p", "fileName": "봄.jpg"}
    response = client.post("/photos", headers=headers, json={"photos": [photo]})
    assert response.json()[0]["missingSizes"] == []

    retry = client.post("/photos", headers=headers, json={"photos": [photo | {"hasImage": True}]})
    assert retry.json()[0]["status"] == "created"
    assert retry.json()[0]["missingSizes"] == ["full", "thumb"]
    assert client.get("/photos").json()[0]["fileKey"] == f"photos:{owner}/p"


@pytest.mark.db
def test_DB_쓰기_실패_후_다시_보내면_전체를_저장한다(account, monkeypatch):
    # given
    client, _ = account()
    payload = {"photos": [{"id": "a", "fileName": "a.jpg"}, {"id": "b", "fileName": "b.jpg"}]}
    readonly = psycopg.conninfo.make_conninfo(
        settings.database_url, options="-c default_transaction_read_only=on"
    )
    # when
    with monkeypatch.context() as scoped:
        scoped.setattr(settings, "database_url", readonly)
        failed = client.post("/photos", json=payload)
    # then
    assert failed.status_code == 503
    assert client.get("/photos").json() == []
    save_results = client.post("/photos", json=payload).json()
    assert [save_result["status"] for save_result in save_results] == ["created", "created"]
