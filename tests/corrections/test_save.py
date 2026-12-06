from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.corrections.repository import CorrectionRepository
from app.main import app

pytestmark = pytest.mark.db


@pytest.fixture
def album(account):
    client, owner = account()
    with psycopg.connect(settings.database_url) as conn:
        conn.execute(
            "insert into photos (owner_id, id, file_name) select %s, id, id "
            "from unnest('{a,b,c}'::text[]) id",
            (owner,),
        )
    return client, owner


def test_두_탭에서_동시에_같은_사진을_제외하면_한_ID로_복구한다(album):
    # given
    client, owner = album
    start = Barrier(2)

    def exclude(correction_id):
        start.wait(timeout=5)
        return client.put(f"/corrections/{correction_id}", json={"type": "exclude", "photoId": "a"})

    # when
    with ThreadPoolExecutor(2) as tabs:
        first, second = tabs.map(exclude, ("left", "right"))
    # then
    assert sorted([first.status_code, second.status_code]) == [200, 201]
    assert first.json() == second.json()
    assert client.get("/corrections").json() == [first.json()]
    alias = "left" if first.json()["id"] == "right" else "right"
    changed = client.put(f"/corrections/{alias}", json={"type": "exclude", "photoId": "b"})
    assert (changed.status_code, changed.json()["code"]) == (409, "CORRECTION_ID_CONFLICT")
    with psycopg.connect(settings.database_url) as conn:
        conn.execute(
            "delete from corrections where owner_id = %s and id = %s", (owner, first.json()["id"])
        )
    assert client.get("/corrections").json() == []
    for old_id in (alias, first.json()["id"]):
        retry = client.put(f"/corrections/{old_id}", json={"type": "exclude", "photoId": "a"})
        assert (retry.status_code, retry.json().get("code")) == (410, "CORRECTION_REMOVED")
    assert (
        client.put("/corrections/fresh", json={"type": "exclude", "photoId": "a"}).status_code
        == 201
    )


def test_다른_계정과_사진_ID가_겹쳐도_자기_사진만_저장한다(album, account):
    # given
    client, owner = album
    other, other_owner = account()
    fields = {"type": "exclude", "photoId": "a"}
    assert client.put("/corrections/id", json=fields).status_code == 201
    # when
    foreign = other.put("/corrections/id", json=fields)
    switched = other.put("/corrections/id", json=fields, headers={"X-User-Id": owner})
    # then
    assert (foreign.status_code, foreign.json()["code"]) == (404, "PHOTO_NOT_FOUND")
    assert (switched.status_code, switched.json()["code"]) == (409, "SESSION_USER_CHANGED")
    with psycopg.connect(settings.database_url) as conn:
        conn.execute(
            "insert into photos (owner_id,id,file_name) values (%s,'a','a')", (other_owner,)
        )
    assert other.put("/corrections/id", json=fields).status_code == 201


@pytest.mark.parametrize(
    "fields",
    [
        {"type": "rename", "anchorPhotoId": "a", "name": "여행"},
        {"type": "exclude", "photoId": "a"},
        {"type": "mode", "fromPhotoId": "a", "mode": "train"},
        {"type": "split", "beforePhotoId": "b"},
        {"type": "transit", "photoIds": ["b", "a"]},
        {"type": "merge", "photoIds": ["a", "b"]},
        {"type": "home", "photoIds": ["b"]},
        {"type": "place", "photoIds": ["c", "a", "b"]},
    ],
)
def test_응답을_못_받고_같은_요청을_다시_보내면_최초_보정을_받는다(album, fields):
    # given
    client, _ = album
    first = client.put("/corrections/id", json=fields)
    # when
    retry = client.put("/corrections/id", json=fields)
    # then
    assert (first.status_code, retry.status_code) == (201, 200)
    assert (
        first.json()
        == retry.json()
        == {**fields, "id": "id", "createdAt": first.json()["createdAt"]}
    )
    assert client.get("/corrections").json() == [first.json()]


def test_사진이_사라져도_처음_보낸_입력을_구별한다(album):
    # given
    client, owner = album
    fields = {"type": "place", "photoIds": ["c", "b", "a"]}
    first = client.put("/corrections/id", json=fields).json()
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("delete from photos where owner_id = %s and id = 'c'", (owner,))
    # when
    retry = client.put("/corrections/id", json=fields)
    changed = client.put("/corrections/id", json={**fields, "photoIds": ["b", "a"]})
    # then
    assert (retry.status_code, retry.json()) == (200, {**first, "photoIds": ["b", "a"]})
    assert (changed.status_code, changed.json()["code"]) == (409, "CORRECTION_ID_CONFLICT")


@pytest.mark.parametrize(
    "fields",
    [
        {"type": "place", "photoIds": ["a"]},
        {"type": "merge", "photoIds": ["b", "b"]},
        {"type": "home", "photoIds": []},
        {"type": "split", "photoId": "a"},
        {"type": "exclude", "photoId": "a", "name": "여행"},
        {"type": "mode", "fromPhotoId": "a", "mode": "boat"},
    ],
)
def test_유형에_맞지_않는_입력은_저장하지_않는다(album, fields):
    # given
    client, _ = album
    # when
    invalid = client.put("/corrections/id", json=fields)
    # then
    assert (invalid.status_code, invalid.json()["code"]) == (422, "VALIDATION_FAILED")
    assert client.get("/corrections").json() == []


def test_마지막_사진_연결의_DB_오류는_보정_전체를_취소한다(album, monkeypatch):
    # given
    client, _ = album
    existing = client.put("/corrections/old", json={"type": "place", "photoIds": ["a", "b"]}).json()
    monkeypatch.setattr(
        CorrectionRepository, "count_owned_photos_for_key_share", lambda self, ids: len(ids)
    )
    # when
    with TestClient(app, raise_server_exceptions=False, base_url="https://testserver") as tab:
        tab.cookies.update(client.cookies)
        failed = tab.put("/corrections/new", json={"type": "place", "photoIds": ["a", "missing"]})
    # then
    assert (failed.status_code, failed.json()["code"]) == (500, "INTERNAL_ERROR")
    assert client.get("/corrections").json() == [existing]
