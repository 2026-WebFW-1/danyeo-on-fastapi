from datetime import UTC, datetime

import psycopg
import pytest

from app.config import settings

pytestmark = pytest.mark.db


def test_같은_계정의_빈_목록이_그대로면_304와_기존_ETag를_받는다(account):
    # given
    client, owner = account()
    first = client.get("/corrections")
    assert (first.status_code, first.json()) == (200, [])
    etag = first.headers["etag"]

    # when
    unchanged = client.get(
        "/corrections", headers={"X-User-Id": owner, "If-None-Match": f'W/{etag}, "old"'}
    )

    # then
    assert (unchanged.status_code, unchanged.content) == (304, b"")
    for response in (first, unchanged):
        assert response.headers["etag"] == etag
        assert response.headers["cache-control"] == "private, no-cache"
        assert response.headers["vary"] == "Cookie, X-User-Id"


@pytest.mark.parametrize("request_from_old_account", [True, False])
def test_계정이_바뀌면_빈_목록도_이전_ETag를_재사용하지_않는다(account, request_from_old_account):
    # given
    old_client, old_owner = account()
    new_client, new_owner = account()
    old_etag = old_client.get("/corrections").headers["etag"]
    headers = {
        "If-None-Match": old_etag,
        "X-User-Id": old_owner if request_from_old_account else new_owner,
    }

    # when
    response = new_client.get("/corrections", headers=headers)

    # then
    if request_from_old_account:
        assert (response.status_code, response.json()["code"]) == (409, "SESSION_USER_CHANGED")
    else:
        assert (response.status_code, response.json()) == (200, [])
        assert response.headers["etag"] != old_etag


def test_세션이_만료되면_조건부_요청도_401이다(account):
    # given
    client, owner = account()
    etag = client.get("/corrections").headers["etag"]
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("update sessions set expires_at = now() where user_id = %s", (owner,))

    # when
    response = client.get("/corrections", headers={"If-None-Match": etag})

    # then
    assert (response.status_code, response.json()["code"]) == (401, "UNAUTHENTICATED")


def test_내_보정만_생성_시각과_ID순으로_읽고_대상은_seq순으로_반환한다(account):
    # given
    client, owner = account()
    _, other_owner = account()
    saved = datetime(2026, 10, 1, 12, tzinfo=UTC)
    later = datetime(2026, 10, 2, 12, tzinfo=UTC)
    with psycopg.connect(settings.database_url) as conn, conn.cursor() as cursor:
        cursor.executemany(
            "insert into photos (owner_id, id, file_name) values (%s, %s, %s)",
            [(owner, photo_id, photo_id) for photo_id in ("left", "right", "anchor")]
            + [(other_owner, "left", "elsewhere")],
        )
        cursor.executemany(
            "insert into corrections (owner_id, id, type, name, mode, created_at) "
            "values (%s, %s, %s, %s, %s, %s)",
            [
                (owner, "a", "exclude", None, None, later),
                (owner, "h", "place", None, None, saved),
                (owner, "g", "home", None, None, saved),
                (owner, "f", "merge", None, None, saved),
                (owner, "e", "split", None, None, saved),
                (owner, "d", "mode", None, "flight", saved),
                (owner, "c", "transit", None, None, saved),
                (owner, "b", "rename", "졸업 여행", None, saved),
                (other_owner, "b", "exclude", None, None, saved),
            ],
        )
        cursor.executemany(
            "insert into correction_photos (owner_id, correction_id, photo_id, seq) "
            "values (%s, %s, %s, %s)",
            [
                (owner, "a", "anchor", 0),
                (owner, "b", "anchor", 0),
                (owner, "c", "left", 0),
                (owner, "d", "anchor", 0),
                (owner, "e", "anchor", 0),
                (owner, "f", "right", 1),
                (owner, "f", "left", 0),
                (owner, "g", "anchor", 0),
                (owner, "h", "anchor", 2),
                (owner, "h", "left", 1),
                (owner, "h", "right", 0),
                (other_owner, "b", "left", 0),
            ],
        )
    expected = [
        {"id": "b", "type": "rename", "name": "졸업 여행", "anchorPhotoId": "anchor"},
        {"id": "c", "type": "transit", "photoIds": ["left"]},
        {"id": "d", "type": "mode", "mode": "flight", "fromPhotoId": "anchor"},
        {"id": "e", "type": "split", "beforePhotoId": "anchor"},
        {"id": "f", "type": "merge", "photoIds": ["left", "right"]},
        {"id": "g", "type": "home", "photoIds": ["anchor"]},
        {"id": "h", "type": "place", "photoIds": ["right", "left", "anchor"]},
        {"id": "a", "type": "exclude", "photoId": "anchor"},
    ]
    for correction in expected:
        created_at = later if correction["id"] == "a" else saved
        correction["createdAt"] = created_at.isoformat().replace("+00:00", "Z")

    # when
    first = client.get("/corrections")
    second = client.get("/corrections")

    # then
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json() == expected


def test_사진이_지워지면_과거_보정과_남은_연결을_유지하고_ETag를_바꾼다(account):
    # given
    client, owner = account()
    with psycopg.connect(settings.database_url) as conn:
        conn.execute(
            "insert into photos (owner_id, id, file_name) "
            "values (%s, 'anchor', 'a'), (%s, 'keep', 'b')",
            (owner, owner),
        )
        conn.execute(
            "insert into corrections (owner_id, id, type) values (%s, '1', 'exclude'), "
            "(%s, '2', 'home'), (%s, '3', 'place')",
            (owner, owner, owner),
        )
        conn.execute(
            "insert into correction_photos (owner_id, correction_id, photo_id, seq) values "
            "(%s, '1', 'anchor', 0), (%s, '2', 'anchor', 0), "
            "(%s, '3', 'keep', 0), (%s, '3', 'anchor', 1)",
            (owner, owner, owner, owner),
        )
    previous = client.get("/corrections")
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("delete from photos where owner_id = %s and id = 'anchor'", (owner,))

    # when
    response = client.get("/corrections", headers={"If-None-Match": previous.headers["etag"]})

    # then
    assert response.status_code == 200
    assert response.headers["etag"] != previous.headers["etag"]
    exclude, home, place = previous.json()
    assert response.json() == [
        {**exclude, "photoId": None},
        {**home, "photoIds": []},
        {**place, "photoIds": ["keep"]},
    ]


def test_DB에_닿지_않으면_목록이나_304_대신_503을_반환한다(account, monkeypatch):
    # given
    client, _ = account()
    etag = client.get("/corrections").headers["etag"]

    # when
    with monkeypatch.context() as patch:
        patch.setattr(settings, "database_url", "postgresql://127.0.0.1:1/unavailable")
        failed = client.get("/corrections", headers={"If-None-Match": etag})

    # then
    assert (failed.status_code, failed.json()["code"]) == (503, "DATABASE_UNAVAILABLE")
    assert client.get("/corrections").json() == []
