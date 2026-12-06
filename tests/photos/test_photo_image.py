from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import psycopg
import pytest

from app.config import settings

pytestmark = pytest.mark.db


@pytest.fixture
def image_bucket(monkeypatch):
    objects = {}

    class Bucket(BaseHTTPRequestHandler):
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
