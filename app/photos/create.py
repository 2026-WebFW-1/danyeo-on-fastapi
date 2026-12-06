from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, Request, Response
from fastapi.responses import JSONResponse

from app.auth.session import SessionToken, different_origin
from app.errors import ErrorBody, ValidationErrorBody
from app.photos.access import open_photo_service_for_session
from app.photos.dto import ConflictingPhotoDTO
from app.photos.models import PhotoCollection as CreatePhotoRequest
from app.photos.models import PhotoConflict, StoredPhoto

router = APIRouter(tags=["사진"])


@router.post(
    "/photos",
    summary="사진 저장과 이미지 이어 올리기",
    response_model=list[StoredPhoto | PhotoConflict],
    responses={
        401: {"model": ErrorBody, "description": "세션이 없거나 만료됨"},
        403: {"model": ErrorBody, "description": "다른 출처의 브라우저 요청"},
        409: {"model": ErrorBody, "description": "요청을 시작한 계정이 바뀜"},
        422: {"model": ValidationErrorBody, "description": "입력값 오류"},
        500: {"model": ErrorBody, "description": "서버 처리 실패"},
        503: {"model": ErrorBody, "description": "DB 연결 또는 쓰기 불가"},
    },
)
def create_photos(
    payload: CreatePhotoRequest,
    request: Request,
    response: Response,
    token: SessionToken,
    expected_user_id: Annotated[UUID | None, Header(alias="X-User-Id")] = None,
    upload_id: Annotated[UUID | None, Header(alias="X-Upload-Id")] = None,
):
    if different_origin(request):
        return JSONResponse(
            {"code": "ORIGIN_MISMATCH", "message": "이 주소에서는 사진을 저장할 수 없어요."},
            status_code=403,
        )
    with open_photo_service_for_session(token, expected_user_id) as service:
        if isinstance(service, JSONResponse):
            return service
        save_results = service.save_photos(payload.to_save_inputs(), upload_id)
    response.headers["Cache-Control"] = "no-store"
    return [
        PhotoConflict.from_dto(save_result)
        if isinstance(save_result, ConflictingPhotoDTO)
        else StoredPhoto.from_dto(save_result)
        for save_result in save_results
    ]
