from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.corrections.repository import CorrectionRepository
from app.main import app

pytestmark = pytest.mark.db
ANCHORS = "/corrections/group/anchors"


def move_payload(expected, source, destination):
    return {"expectedPhotoIds": expected, "fromPhotoId": source, "toPhotoId": destination}


def test_병합의_한_자리만_옮기고_원래_저장과_이동을_재시도한다(album):
    client, owner = album
    original = {"type": "merge", "photoIds": ["a", "b"]}
    saved = client.put("/corrections/group", json=original).json()
    later = client.put("/corrections/later", json={"type": "exclude", "photoId": "b"}).json()
    payload = move_payload(["a", "b"], "b", "c")

    for _ in range(2):
        response = client.patch(ANCHORS, json=payload, headers={"X-User-Id": owner})
        assert (response.status_code, response.content) == (204, b"")
        assert response.headers["cache-control"] == "no-store"

    moved = {**saved, "photoIds": ["a", "c"]}
    assert client.get("/corrections").json() == [moved, later]
    replay = client.put("/corrections/group", json=original)
    assert (replay.status_code, replay.json()) == (200, moved)
    with psycopg.connect(settings.database_url) as connection:
        assert connection.execute(
            "select original_photo_ids from correction_save_requests where owner_id=%s "
            "and request_id='group'",
            (owner,),
        ).fetchone() == (["a", "b"],)


def test_도착지가_다른_자리에_있거나_나머지_순서가_바뀌면_옮기지_않는다(album):
    client, _ = album
    saved = client.put("/corrections/group", json={"type": "merge", "photoIds": ["c", "b"]}).json()
    for stale in (
        move_payload(["c", "b"], "b", "c"),
        move_payload(["b", "a"], "a", "c"),
        move_payload(["a", "b"], "b", "c"),
        move_payload(["b", "c"], "b", "a"),
    ):
        failed = client.patch(ANCHORS, json=stale)
        assert (failed.status_code, failed.json()["code"]) == (409, "CORRECTION_ANCHOR_CONFLICT")
    assert client.get("/corrections").json() == [saved]


def test_일부_사진이_지워진_병합은_남은_seq를_보존한다(album):
    client, owner = album
    original = {"type": "merge", "photoIds": ["a", "b"]}
    assert client.put("/corrections/group", json=original).status_code == 201
    assert client.delete("/photos?id=a").status_code == 204
    payload = move_payload(["b"], "b", "c")
    assert client.patch(ANCHORS, json=payload).status_code == 204
    assert client.delete("/photos?id=b").status_code == 204
    assert client.patch(ANCHORS, json=payload).status_code == 204
    with psycopg.connect(settings.database_url) as connection:
        assert connection.execute(
            "select seq, photo_id from correction_photos where owner_id=%s", (owner,)
        ).fetchall() == [(1, "c")]
    assert client.put("/corrections/group", json=original).json()["photoIds"] == ["c"]


def test_동시에_다른_도착점으로_옮기면_한_탭만_성공한다(album):
    client, _ = album
    assert client.put("/corrections/group", json={"type": "split", "beforePhotoId": "a"}).is_success
    gate = Barrier(2)

    def move_to(destination):
        gate.wait(timeout=5)
        return client.patch(ANCHORS, json=move_payload(["a"], "a", destination))

    with ThreadPoolExecutor(2) as tabs:
        responses = dict(zip(("b", "c"), tabs.map(move_to, ("b", "c")), strict=True))
    assert sorted(response.status_code for response in responses.values()) == [204, 409]
    current = client.get("/corrections").json()[0]["beforePhotoId"]
    assert responses[current].status_code == 204
    assert client.patch(ANCHORS, json=move_payload(["a"], "a", current)).status_code == 204


def test_내_보정과_도착_사진만_옮기고_다른_보정_유형은_거부한다(album, account):
    client, owner = album
    other, other_owner = account()
    assert other.post("/photos", json={"photos": [{"id": "foreign", "fileName": "x"}]}).is_success
    foreign = other.put("/corrections/group", json={"type": "split", "beforePhotoId": "foreign"})
    assert foreign.status_code == 201
    payload = move_payload(["a"], "a", "c")
    missing = client.patch(ANCHORS, json=payload)
    assert (missing.status_code, missing.json()["code"]) == (404, "CORRECTION_NOT_FOUND")
    saved = client.put("/corrections/group", json={"type": "exclude", "photoId": "a"}).json()
    for photo_id in ("absent", "foreign"):
        response = client.patch(ANCHORS, json=move_payload(["a"], "a", photo_id))
        assert (response.status_code, response.json()["code"]) == (404, "PHOTO_NOT_FOUND")
    wrong_type = client.patch(ANCHORS, json=payload, headers={"X-User-Id": owner})
    switched = client.patch(ANCHORS, json=payload, headers={"X-User-Id": other_owner})
    anonymous = TestClient(app).patch(ANCHORS, json=payload)
    origin = client.patch(ANCHORS, json=payload, headers={"Origin": "https://other.example"})
    for response, status, code in [
        (wrong_type, 409, "CORRECTION_ANCHOR_CONFLICT"),
        (switched, 409, "SESSION_USER_CHANGED"),
        (anonymous, 401, "UNAUTHENTICATED"),
        (origin, 403, "ORIGIN_MISMATCH"),
    ]:
        assert (response.status_code, response.json()["code"]) == (status, code)
    assert client.get("/corrections").json() == [saved]
    assert other.get("/corrections").json() == [foreign.json()]


def test_잘못된_이동_입력은_422다(album):
    client, _ = album
    for invalid in (
        {},
        move_payload([], "a", "b"),
        move_payload(["a", "a"], "a", "b"),
        move_payload(["a"], "b", "c"),
        move_payload(["a"], "a", "a"),
        move_payload(["a"], "a", ""),
    ):
        response = client.patch(ANCHORS, json=invalid)
        assert (response.status_code, response.json()["code"]) == (422, "VALIDATION_FAILED")


@pytest.mark.parametrize(
    ("failure", "status", "code"),
    [
        (RuntimeError, 500, "INTERNAL_ERROR"),
        (psycopg.OperationalError, 503, "DATABASE_UNAVAILABLE"),
    ],
)
def test_연결_갱신_직후_실패하면_원래_기준으로_다시_이동할_수_있다(
    album, monkeypatch, failure, status, code
):
    client, _ = album
    saved = client.put("/corrections/group", json={"type": "split", "beforePhotoId": "a"}).json()
    payload = move_payload(["a"], "a", "b")

    replace = CorrectionRepository.replace_linked_photo

    def fail_after_update(repository, *args):
        replace(repository, *args)
        raise failure("write failed")

    with TestClient(app, base_url="https://testserver", raise_server_exceptions=False) as browser:
        browser.cookies.update(client.cookies)
        with monkeypatch.context() as patch:
            patch.setattr(CorrectionRepository, "replace_linked_photo", fail_after_update)
            response = browser.patch(ANCHORS, json=payload)
    assert (response.status_code, response.json()["code"]) == (status, code)
    assert client.get("/corrections").json() == [saved]
    assert client.patch(ANCHORS, json=payload).status_code == 204


def test_DB에서_갱신한_연결이_0개면_이동_성공을_반환하지_않는다(album, monkeypatch):
    client, _ = album
    saved = client.put("/corrections/group", json={"type": "split", "beforePhotoId": "a"}).json()
    replace = CorrectionRepository.replace_linked_photo

    def update_missing_link(repository, correction_id, from_photo_id, to_photo_id):
        return replace(repository, correction_id, "missing", to_photo_id)

    monkeypatch.setattr(CorrectionRepository, "replace_linked_photo", update_missing_link)
    response = client.patch(ANCHORS, json=move_payload(["a"], "a", "b"))
    assert response.status_code == 409
    assert response.json()["code"] == "CORRECTION_ANCHOR_CONFLICT"
    assert client.get("/corrections").json() == [saved]
