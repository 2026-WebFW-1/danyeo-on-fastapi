import hashlib
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, Response
from fastapi.responses import JSONResponse

from app.auth.session import SessionToken
from app.errors import ErrorBody, ValidationErrorBody
from app.photos.access import open_photo_service_for_session
from app.photos.models import Photo as PhotoResponse
from app.photos.models import photo_list

router = APIRouter(tags=["사진"])


@router.get(
    "/photos",
    summary="내 사진 전체 목록",
    response_model=list[PhotoResponse],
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
    with open_photo_service_for_session(token, expected_user_id) as service:
        if isinstance(service, JSONResponse):
            return service
        listing = service.list_photos()

    body = photo_list.dump_json([PhotoResponse.from_dto(photo) for photo in listing.photos])
    # 빈 목록의 본문은 모든 계정에서 같으므로 계정도 검증값에 포함한다.
    etag = '"' + hashlib.sha256(listing.owner.bytes + body).hexdigest() + '"'
    headers = {"ETag": etag, "Cache-Control": "private, no-cache", "Vary": "Cookie, X-User-Id"}
    tags = [tag.strip() for tag in (if_none_match or "").split(",")]
    if "*" in tags or any(tag.removeprefix("W/") == etag for tag in tags):
        return Response(status_code=304, headers=headers)
    return Response(body, media_type="application/json", headers=headers)
