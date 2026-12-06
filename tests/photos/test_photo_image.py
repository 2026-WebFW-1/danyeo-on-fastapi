from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from threading import Thread

import psycopg
import pytest
from PIL import Image

from app.config import settings
from app.photos.repository import PhotoRepository

pytestmark = pytest.mark.db


@pytest.fixture
def image_bucket(monkeypatch):
    objects = {}

    class Bucket(BaseHTTPRequestHandler):
        def do_PUT(self):
            objects[self.path] = self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.end_headers()

        def do_GET(self):
            image = objects.get(self.path)
            if image is None:
                self.send_response(404)
                self.send_header("Content-Type", "application/xml")
                self.end_headers()
                self.wfile.write(b"<Error><Code>NoSuchKey</Code></Error>")
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(image)))
            self.end_headers()
            self.wfile.write(image)

    with ThreadingHTTPServer(("127.0.0.1", 0), Bucket) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
        monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test-key")
        monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
        monkeypatch.setattr(settings, "photo_s3_endpoint", f"http://127.0.0.1:{server.server_port}")
        try:
            yield objects
        finally:
            server.shutdown()
            thread.join()


def register_sizes(owner, photo_id, *sizes):
    with psycopg.connect(settings.database_url) as connection:
        connection.execute(
            "insert into photos(owner_id,id,file_name,file_key) values (%s,%s,'여행.jpg',%s)",
            (owner, photo_id, f"photos:{owner}/{photo_id}"),
        )
        for size in sizes:
            connection.execute(
                "insert into photo_images values (%s,%s,%s)", (owner, photo_id, size)
            )


@pytest.mark.parametrize("photo_id", ["p_a", ".."])
def test_선택한_크기의_실제_바이트와_형식을_읽는다(account, image_bucket, photo_id):
    # given
    client, owner = account()
    register_sizes(owner, photo_id, "full", "thumb")
    jpeg = bytes.fromhex("ffd8ffe0") + b"jpeg"
    webp = b"RIFF\x0c\0\0\0WEBPVP8L" + bytes(4)
    image_bucket[f"/photos/{owner}/thumb/{photo_id}.webp"] = jpeg
    image_bucket[f"/photos/{owner}/full/{photo_id}.webp"] = webp

    # when
    thumb = client.get("/photos/image/thumb", params={"id": photo_id, "owner": owner})
    full = client.get("/photos/image/full", params={"id": photo_id, "owner": owner})

    # then
    assert thumb.status_code == full.status_code == 200
    assert thumb.content == jpeg and thumb.headers["content-type"] == "image/jpeg"
    assert full.content == webp and full.headers["content-type"] == "image/webp"
    assert "no-store" in thumb.headers["cache-control"]


@pytest.mark.parametrize("sizes", [("thumb",), ("full",)])
def test_등록하지_않은_크기와_실제_객체가_없는_크기는_404다(account, image_bucket, sizes):
    # given
    client, owner = account()
    register_sizes(owner, "p", *sizes)

    # when
    response = client.get("/photos/image/full", params={"id": "p"})

    # then
    assert response.status_code == 404
    assert response.json()["code"] == "PHOTO_IMAGE_NOT_FOUND"
    assert "no-store" in response.headers["cache-control"]


def test_계정이_바뀌면_같은_ID의_이미지를_반환하지_않는다(account):
    # given
    _, previous = account()
    client, current = account()
    register_sizes(current, "p", "thumb")

    # when
    response = client.get("/photos/image/thumb", params={"id": "p", "owner": previous})

    # then
    assert response.status_code == 409
    assert response.json()["code"] == "SESSION_USER_CHANGED"


def test_저장소를_사용할_수_없으면_크기_없음으로_응답하지_않는다(account, monkeypatch):
    # given
    client, owner = account()
    register_sizes(owner, "p", "thumb")
    monkeypatch.setattr(settings, "photo_s3_endpoint", None)

    # when
    response = client.get("/photos/image/thumb", params={"id": "p"})

    # then
    assert response.status_code == 503
    assert response.json()["code"] == "PHOTO_STORAGE_UNAVAILABLE"
    assert "no-store" in response.headers["cache-control"]


def encoded_image(file_format, width=3):
    buffer = BytesIO()
    Image.new("RGB", (width, 2), "blue").save(buffer, format=file_format)
    return buffer.getvalue()


@pytest.fixture
def upload_target(account):
    client, owner = account()
    payload = {"photos": [{"id": "..", "fileName": "가을.jpg", "hasImage": True}]}
    row = client.post("/photos", json=payload).json()[0]
    return client, owner, {"id": "..", "uploadedAt": row["uploadedAt"]}, payload


def put_image(client, params, content, mime="image/jpeg", size="thumb", **headers):
    return client.put(
        f"/photos/image/{size}",
        params=params,
        content=content,
        headers={"Content-Type": mime, **headers},
    )


def test_실패한_크기만_다시_보내면_두_이미지가_보인다(upload_target, image_bucket, monkeypatch):
    # given
    client, _, params, payload = upload_target
    jpeg, webp = encoded_image("JPEG"), encoded_image("WEBP")
    assert put_image(client, params, jpeg).status_code == 204
    # when
    with monkeypatch.context() as scoped:
        scoped.setattr(settings, "photo_s3_endpoint", None)
        failed = put_image(client, params, webp, "image/webp", "full")
    remaining = client.post("/photos", json=payload).json()[0]["missingSizes"]
    retried = put_image(client, params, webp, "image/webp", "full")
    repeated = put_image(client, params, webp, "image/webp", "full")
    # then
    assert failed.status_code == 503 and failed.json()["code"] == "PHOTO_STORAGE_UNAVAILABLE"
    assert remaining == ["full"]
    assert retried.status_code == repeated.status_code == 204 and repeated.content == b""
    assert len(image_bucket) == 2
    for size, content, mime in [("thumb", jpeg, "image/jpeg"), ("full", webp, "image/webp")]:
        read = client.get(f"/photos/image/{size}", params=params)
        assert read.content == content and read.headers["content-type"] == mime


def test_교체한_바이트는_DB에_등록해야_보인다(upload_target, image_bucket, monkeypatch):
    # given
    client, _, params, _ = upload_target
    jpeg, webp = encoded_image("JPEG"), encoded_image("WEBP")
    assert put_image(client, params, jpeg).status_code == 204
    register_image = PhotoRepository.register_image_object

    def lose_connection_before_registering(repository, *args):
        repository.connection.close()
        register_image(repository, *args)

    # when
    with monkeypatch.context() as scoped:
        scoped.setattr(PhotoRepository, "register_image_object", lose_connection_before_registering)
        failed = put_image(client, params, webp, "image/webp")
    previous = client.get("/photos/image/thumb", params=params)
    replaced = put_image(client, params, webp, "image/webp")
    # then
    assert failed.status_code == 503 and failed.json()["code"] == "DATABASE_UNAVAILABLE"
    assert webp in image_bucket.values() and previous.content == jpeg
    assert replaced.status_code == 204
    assert client.get("/photos/image/thumb", params=params).content == webp


def test_삭제하고_재등록한_사진에_이전_바이트를_올리지_않는다(upload_target, image_bucket):
    # given
    client, _, params, payload = upload_target
    jpeg = encoded_image("JPEG")
    assert put_image(client, params, jpeg).status_code == 204
    assert client.delete("/photos", params=params).status_code == 204
    # when
    deleted = put_image(client, params, jpeg)
    recreated = client.post("/photos", json=payload).json()[0]
    stale = put_image(client, params, jpeg)
    # then
    assert deleted.status_code == 404 and recreated["uploadedAt"] != params["uploadedAt"]
    assert stale.status_code == 412
    assert client.get("/photos/image/thumb", params=params).status_code == 404


def test_다른_계정이나_출처에서_이미지를_쓰지_못한다(upload_target, account, image_bucket):
    # given
    client, owner, params, _ = upload_target
    other, other_owner = account()
    jpeg = encoded_image("JPEG")
    # when
    switched = put_image(other, params, jpeg, **{"X-User-Id": owner})
    missing = put_image(other, params, jpeg, **{"X-User-Id": other_owner})
    foreign = put_image(client, params, jpeg, Origin="https://other.test")
    client.cookies.clear()
    anonymous = put_image(client, params, jpeg)
    # then
    assert [r.status_code for r in (switched, missing, foreign, anonymous)] == [409, 404, 403, 401]
    assert not image_bucket


@pytest.mark.parametrize("file_key", [None, "demo:봄", "public:봄", "photos:다른계정/사진"])
def test_업로드_경로가_다른_원본을_보호한다(upload_target, image_bucket, file_key):
    # given
    client, owner, params, _ = upload_target
    with psycopg.connect(settings.database_url) as connection:
        connection.execute("update photos set file_key=%s where owner_id=%s", (file_key, owner))
    # when
    result = put_image(client, params, encoded_image("JPEG"))
    # then
    assert result.status_code == 409 and result.json()["code"] == "PHOTO_NOT_UPLOADABLE"
    assert not image_bucket


def test_잘못된_크기나_본문은_버킷에_쓰지_않는다(upload_target, image_bucket):
    # given
    client, _, params, _ = upload_target
    jpeg = encoded_image("JPEG")
    # when
    wrong_size = put_image(client, params, jpeg, size="large")
    for content, mime, status in [
        (jpeg, "image/webp", 415),
        (jpeg, "image/png", 415),
        (b"", "image/jpeg", 415),
        (jpeg[:24], "image/jpeg", 415),
        (encoded_image("JPEG", width=401), "image/jpeg", 415),
        (jpeg + bytes(1048576), "image/jpeg", 413),
        (iter((jpeg, bytes(1048576))), "image/jpeg", 413),
    ]:
        assert put_image(client, params, content, mime).status_code == status
    # then
    assert wrong_size.status_code == 422 and not image_bucket
