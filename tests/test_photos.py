from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app

pytestmark = pytest.mark.db

client = TestClient(app)


@pytest.fixture
def owner_id():
    owner = str(uuid4())
    yield owner
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("delete from photos where owner_id = %s", (owner,))


def new_photo_id() -> str:
    return f"p_{uuid4().hex[:12]}"


def save_photos(owner_id: str, *photos: dict):
    return client.post("/photos", headers={"X-User-Id": owner_id}, json={"photos": list(photos)})


def count_photos(owner_id: str) -> int:
    with psycopg.connect(settings.database_url) as conn:
        return conn.execute(
            "select count(*) from photos where owner_id = %s", (owner_id,)
        ).fetchone()[0]


def test_새_사진은_saved로_저장된다(owner_id):
    # given
    photo = {"id": new_photo_id(), "contentHash": "a" * 64, "fileName": "image.jpg"}

    # when
    response = save_photos(owner_id, photo)

    # then
    assert response.status_code == 200
    assert response.json() == {
        "results": [{"id": photo["id"], "status": "saved", "existingId": None}]
    }


def test_같은_요청을_다시_보내도_saved다(owner_id):
    # given
    photo = {"id": new_photo_id(), "contentHash": "a" * 64, "fileName": "image.jpg"}
    save_photos(owner_id, photo)

    # when
    response = save_photos(owner_id, photo)

    # then
    assert response.json()["results"][0]["status"] == "saved"
    assert count_photos(owner_id) == 1


def test_같은_파일을_다른_ID로_보내면_기존_ID를_알려준다(owner_id):
    # given
    first = {"id": new_photo_id(), "contentHash": "a" * 64, "fileName": "image.jpg"}
    save_photos(owner_id, first)
    same_file_new_id = {**first, "id": new_photo_id()}

    # when
    response = save_photos(owner_id, same_file_new_id)

    # then
    assert response.json()["results"] == [
        {"id": same_file_new_id["id"], "status": "duplicate", "existingId": first["id"]}
    ]


def test_같은_ID에_다른_파일이면_conflict다(owner_id):
    # given
    first = {"id": new_photo_id(), "contentHash": "a" * 64, "fileName": "image.jpg"}
    save_photos(owner_id, first)
    same_id_other_file = {**first, "contentHash": "b" * 64}

    # when
    response = save_photos(owner_id, same_id_other_file)

    # then
    assert response.json()["results"][0]["status"] == "conflict"


def test_시각이_없고_파일명이_같아도_내용이_다르면_둘_다_저장된다(owner_id):
    # given
    first = {"id": new_photo_id(), "contentHash": "a" * 64, "fileName": "image.jpg"}
    second = {"id": new_photo_id(), "contentHash": "b" * 64, "fileName": "image.jpg"}

    # when
    response = save_photos(owner_id, first, second)

    # then
    assert [result["status"] for result in response.json()["results"]] == ["saved", "saved"]


def test_형식이_틀린_사진이_섞이면_요청_전체를_거부한다(owner_id):
    # given
    valid = {"id": new_photo_id(), "contentHash": "a" * 64, "fileName": "a.jpg"}
    out_of_range = {
        "id": new_photo_id(),
        "contentHash": "b" * 64,
        "fileName": "b.jpg",
        "lat": 95.0,
        "lng": 0.0,
    }

    # when
    response = save_photos(owner_id, valid, out_of_range)

    # then
    assert response.status_code == 422
    assert count_photos(owner_id) == 0
