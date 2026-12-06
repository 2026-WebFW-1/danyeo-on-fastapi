from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app

pytestmark = pytest.mark.db


def test_실제_제외_ID로_복구하면_사진은_남고_이전_저장은_다시_적용되지_않는다(album):
    # given
    client, owner = album
    payload = {"type": "exclude", "photoId": "a"}
    first = client.put("/corrections/first", json=payload)
    alias = client.put("/corrections/alias", json=payload)
    assert first.status_code == 201 and alias.json()["id"] == "first"
    before = client.get("/photos").json()
    # when
    assert client.delete("/corrections/alias").status_code == 204
    assert client.get("/corrections").json() == [first.json()]
    deleted = client.delete("/corrections/first", headers={"X-User-Id": owner})
    # then
    assert (deleted.status_code, deleted.content) == (204, b"")
    assert deleted.headers["cache-control"] == "no-store"
    with psycopg.connect(settings.database_url) as connection:
        links = connection.execute(
            "select photo_id from correction_photos where owner_id=%s", (owner,)
        )
        assert links.fetchall() == []
        receipts = connection.execute(
            """select request_id, correction_id, original_photo_ids from correction_save_requests
               where owner_id=%s order by request_id""",
            (owner,),
        )
        assert receipts.fetchall() == [("alias", None, ["a"]), ("first", None, ["a"])]
    assert client.get("/corrections").json() == []
    assert client.get("/photos").json() == before
    for request_id in ("first", "alias"):
        retry = client.put(f"/corrections/{request_id}", json=payload)
        assert (retry.status_code, retry.json()["code"]) == (410, "CORRECTION_REMOVED")


def test_이전_복구를_다시_보내도_새_ID로_제외한_사진은_남는다(album):
    # given
    client, _ = album
    fields = {"type": "exclude", "photoId": "a"}
    assert client.put("/corrections/old", json=fields).status_code == 201
    assert client.delete("/corrections/old").status_code == 204
    fresh = client.put("/corrections/fresh", json=fields)
    assert fresh.status_code == 201

    # when
    repeated = client.delete("/corrections/old")

    # then
    assert (repeated.status_code, repeated.content) == (204, b"")
    assert client.get("/corrections").json() == [fresh.json()]


def test_삭제는_현재_계정_보정만_해제하고_없는_ID도_204다(album, account):
    # given
    client, _ = album
    other, _ = account()
    assert other.post("/photos", json={"photos": [{"id": "a", "fileName": "a.jpg"}]}).is_success
    payload = {"type": "split", "beforePhotoId": "a"}
    saved = other.put("/corrections/shared", json=payload)
    assert saved.status_code == 201

    # when
    missing = client.delete("/corrections/shared")
    assert client.put("/corrections/shared", json=payload).status_code == 201
    own = client.delete("/corrections/shared")

    # then
    assert (missing.status_code, missing.content) == (own.status_code, own.content) == (204, b"")
    assert client.get("/corrections").json() == []
    assert other.get("/corrections").json() == [saved.json()]


def test_인증_출처_계정_확인에_실패하면_보정이_남는다(album, account):
    # given
    client, _ = album
    _, other_owner = account()
    saved = client.put("/corrections/old", json={"type": "merge", "photoIds": ["a", "b"]})
    assert saved.status_code == 201

    # when
    anonymous = TestClient(app).delete("/corrections/old")
    foreign_origin = client.delete("/corrections/old", headers={"Origin": "https://other.example"})
    switched = client.delete("/corrections/old", headers={"X-User-Id": other_owner})

    # then
    assert (anonymous.status_code, anonymous.json()["code"]) == (401, "UNAUTHENTICATED")
    assert (foreign_origin.status_code, foreign_origin.json()["code"]) == (403, "ORIGIN_MISMATCH")
    assert (switched.status_code, switched.json()["code"]) == (409, "SESSION_USER_CHANGED")
    assert client.get("/corrections").json() == [saved.json()]


def test_보정_삭제_커밋이_실패하면_목록과_사진_연결과_저장_이력이_남는다(album, monkeypatch):
    # given
    client, _ = album
    payload = {"type": "merge", "photoIds": ["b", "a"]}
    saved = client.put("/corrections/group", json=payload)
    assert saved.status_code == 201

    def fail_commit(connection):
        raise psycopg.OperationalError("commit unavailable")

    # when
    with monkeypatch.context() as scoped:
        scoped.setattr(psycopg.Connection, "commit", fail_commit)
        failed = client.delete("/corrections/group")

    # then
    assert (failed.status_code, failed.json()["code"]) == (503, "DATABASE_UNAVAILABLE")
    assert client.get("/corrections").json() == [saved.json()]
    replay = client.put("/corrections/group", json=payload)
    assert (replay.status_code, replay.json()) == (200, saved.json())
    assert client.delete("/corrections/group").status_code == 204


def test_두_탭의_저장_재시도와_복구가_겹쳐도_제외가_되살아나지_않는다(album):
    # given
    client, _ = album
    payload = {"type": "exclude", "photoId": "a"}
    assert client.put("/corrections/old", json=payload).status_code == 201
    gate = Barrier(2)

    def retry_or_restore(method):
        gate.wait(timeout=5)
        if method == "PUT":
            return client.put("/corrections/old", json=payload)
        return client.delete("/corrections/old")

    # when
    with ThreadPoolExecutor(2) as tabs:
        replay, restore = tabs.map(retry_or_restore, ("PUT", "DELETE"))

    # then
    assert replay.status_code in (200, 410)
    assert restore.status_code == 204
    assert client.get("/corrections").json() == []
    late = client.put("/corrections/old", json=payload)
    assert (late.status_code, late.json()["code"]) == (410, "CORRECTION_REMOVED")
