from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, Query, Request, Response
from fastapi.responses import JSONResponse
from psycopg.errors import ReadOnlySqlTransaction
from pydantic import AwareDatetime, StringConstraints

from app.auth.session import SessionToken, different_origin
from app.errors import ErrorBody, ValidationErrorBody
from app.photos.access import open_photo_service_for_session
from app.photos.service import DeleteResult

router = APIRouter(tags=["사진"])
PhotoId = Annotated[str, StringConstraints(min_length=1, pattern=r"^[^\x00]+$")]


@router.delete(
    "/photos",
    summary="내 사진 한 장 영구 삭제",
    status_code=204,
    response_class=Response,
    responses={
        401: {"model": ErrorBody, "description": "세션이 없거나 만료됨"},
        403: {"model": ErrorBody, "description": "다른 출처의 브라우저 요청"},
        404: {"model": ErrorBody, "description": "내 사진 목록에 대상이 없음"},
        409: {"model": ErrorBody, "description": "요청을 시작한 계정이 바뀜"},
        412: {"model": ErrorBody, "description": "같은 ID로 새 사진이 등록됨"},
        422: {"model": ValidationErrorBody, "description": "사진 ID 한 개가 필요함"},
        500: {"model": ErrorBody, "description": "서버 처리 실패"},
        503: {"model": ErrorBody, "description": "DB 연결 또는 쓰기 불가"},
    },
)
def delete_photo(
    request: Request,
    token: SessionToken,
    photo_ids: Annotated[list[PhotoId], Query(alias="id", min_length=1, max_length=1)],
    uploaded_at: Annotated[AwareDatetime | None, Query(alias="uploadedAt")] = None,
    expected_user_id: Annotated[UUID | None, Header(alias="X-User-Id")] = None,
) -> Response:
    if different_origin(request):
        return JSONResponse(
            {"code": "ORIGIN_MISMATCH", "message": "이 주소에서는 사진을 지울 수 없어요."},
            status_code=403,
        )
    try:
        with open_photo_service_for_session(token, expected_user_id) as service:
            if isinstance(service, JSONResponse):
                return service
            result = service.delete_photo(photo_ids[0], uploaded_at)
    except ReadOnlySqlTransaction:
        return JSONResponse(
            {"code": "PHOTO_DELETE_REJECTED", "message": "DB가 사진 삭제를 거부했어요."},
            status_code=503,
        )
    if result is DeleteResult.DELETED:
        return Response(status_code=204, headers={"Cache-Control": "no-store"})
    status, code, message = {
        DeleteResult.NOT_FOUND: (404, "PHOTO_NOT_FOUND", "내 사진 목록에 없는 사진이에요."),
        DeleteResult.CHANGED: (412, "PHOTO_CHANGED", "같은 ID로 새 사진이 등록됐어요."),
        DeleteResult.REJECTED: (409, "PHOTO_DELETE_REJECTED", "DB가 사진 삭제를 거부했어요."),
    }[result]
    return JSONResponse({"code": code, "message": message}, status_code=status)
