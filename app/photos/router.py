import hashlib
from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import APIRouter, Header, Response
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from pydantic import AwareDatetime, BaseModel, NaiveDatetime, TypeAdapter

from app.auth.session import SessionToken, session_account, unauthenticated
from app.config import settings
from app.errors import ErrorBody, ValidationErrorBody

router = APIRouter(tags=["사진"])


class ImageSizes(BaseModel):
    full: bool
    thumb: bool


class Photo(BaseModel):
    id: str
    ownerId: UUID
    fileName: str
    fileKey: str | None
    takenAt: NaiveDatetime | None
    offset: str | None
    lat: float | None
    lng: float | None
    uploadedAt: AwareDatetime
    images: ImageSizes


photo_list = TypeAdapter(list[Photo])


@router.get(
    "/photos",
    summary="내 사진 전체 목록",
    response_model=list[Photo],
    responses={
        304: {"description": "현재 계정의 사진 목록이 바뀌지 않음"},
        401: {"model": ErrorBody, "description": "세션이 없거나 만료됨"},
        409: {"model": ErrorBody, "description": "요청을 시작한 계정이 바뀜"},
        422: {"model": ValidationErrorBody, "description": "계정 ID 형식 오류"},
        500: {"model": ErrorBody, "description": "서버 처리 실패"},
        503: {"model": ErrorBody, "description": "DB 연결 불가"},
    },
)
def get_photos(
    token: SessionToken,
    expected_user_id: Annotated[UUID | None, Header(alias="X-User-Id")] = None,
    if_none_match: Annotated[str | None, Header()] = None,
) -> Response:
    if not token:
        return unauthenticated()

    with psycopg.connect(settings.database_url, connect_timeout=3, row_factory=dict_row) as conn:
        account = session_account(conn, token)
        if account is None:
            return unauthenticated()
        owner = account["id"]
        if expected_user_id is not None and expected_user_id != owner:
            return JSONResponse(
                {"code": "SESSION_USER_CHANGED", "message": "로그인한 계정이 바뀌었어요."},
                status_code=409,
                headers={"Cache-Control": "no-store"},
            )
        rows = conn.execute(
            """
            select p.id, p.owner_id as "ownerId", p.file_name as "fileName",
                   p.file_key as "fileKey",
                   p.taken_at as "takenAt", p.utc_offset as "offset", p.lat, p.lng,
                   p.uploaded_at as "uploadedAt",
                   json_build_object('full', exists (
                       select from photo_images i where (i.owner_id, i.photo_id, i.size)
                           = (p.owner_id, p.id, 'full')
                   ), 'thumb', exists (
                       select from photo_images i where (i.owner_id, i.photo_id, i.size)
                           = (p.owner_id, p.id, 'thumb')
                   )) as images
            from photos p where p.owner_id = %s order by p.taken_at nulls last, p.id
            """,
            (owner,),
        ).fetchall()

    body = photo_list.dump_json(photo_list.validate_python(rows))
    # 빈 목록의 본문은 모든 계정에서 같으므로 계정도 검증값에 포함한다.
    etag = '"' + hashlib.sha256(owner.bytes + body).hexdigest() + '"'
    headers = {"ETag": etag, "Cache-Control": "private, no-cache", "Vary": "Cookie, X-User-Id"}
    tags = [tag.strip() for tag in (if_none_match or "").split(",")]
    if "*" in tags or any(tag.removeprefix("W/") == etag for tag in tags):
        return Response(status_code=304, headers=headers)
    return Response(body, media_type="application/json", headers=headers)
