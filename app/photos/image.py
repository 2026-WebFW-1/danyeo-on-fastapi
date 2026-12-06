from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Response
from fastapi.responses import JSONResponse

from app.auth.session import SessionToken
from app.errors import ErrorBody, ValidationErrorBody
from app.photos.access import open_photo_service_for_session
from app.photos.storage import PhotoStorageUnavailable, image_media_type, read_image_object

router = APIRouter(tags=["사진"])
NO_STORE = {"Cache-Control": "private, no-store"}


@router.get(
    "/photos/image/{size}",
    summary="내 사진 이미지 조회",
    response_class=Response,
    responses={
        200: {"content": {"image/webp": {}, "image/jpeg": {}}},
        401: {"model": ErrorBody, "description": "세션이 없거나 만료됨"},
        404: {"model": ErrorBody, "description": "요청한 크기의 이미지가 없음"},
        409: {"model": ErrorBody, "description": "요청을 시작한 계정이 바뀜"},
        422: {"model": ValidationErrorBody, "description": "사진 ID, 크기 또는 계정 형식 오류"},
        500: {"model": ErrorBody, "description": "저장된 이미지 형식 또는 서버 처리 오류"},
        503: {"model": ErrorBody, "description": "DB 또는 이미지 저장소 사용 불가"},
    },
)
def get_photo_image(
    size: Literal["thumb", "full"],
    photo_id: Annotated[str, Query(alias="id", min_length=1, pattern=r"^[^/\x00]+$")],
    token: SessionToken,
    expected_owner: Annotated[UUID | None, Query(alias="owner")] = None,
) -> Response:
    with open_photo_service_for_session(token, expected_owner) as service:
        if isinstance(service, JSONResponse):
            return service
        image_object_key = service.find_image_object_key(photo_id, size)

    try:
        content = read_image_object(image_object_key) if image_object_key is not None else None
    except PhotoStorageUnavailable:
        return JSONResponse(
            {"code": "PHOTO_STORAGE_UNAVAILABLE", "message": "이미지 저장소에 연결할 수 없어요."},
            status_code=503,
            headers=NO_STORE,
        )
    if content is None:
        return JSONResponse(
            {"code": "PHOTO_IMAGE_NOT_FOUND", "message": "이 크기의 이미지가 없어요."},
            status_code=404,
            headers=NO_STORE,
        )
    return Response(content, media_type=image_media_type(content), headers=NO_STORE)
