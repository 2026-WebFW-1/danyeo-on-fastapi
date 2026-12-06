from io import BytesIO
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.responses import JSONResponse
from PIL import Image
from pydantic import AwareDatetime

from app.auth.session import SessionToken, different_origin
from app.errors import ErrorBody, ValidationErrorBody
from app.photos.access import open_photo_service_for_session
from app.photos.service import ImageUploadResult
from app.photos.storage import PhotoStorageUnavailable

router = APIRouter(tags=["사진"])
MAX_IMAGE_BYTES = 1024 * 1024
IMAGE_FORMATS = {"image/webp": "WEBP", "image/jpeg": "JPEG"}


async def read_limited_image(
    request: Request,
    declared_bytes: Annotated[int | None, Header(alias="Content-Length", ge=0)] = None,
) -> bytes | None:
    if declared_bytes is not None and declared_bytes > MAX_IMAGE_BYTES:
        return None
    body = BytesIO()
    async for chunk in request.stream():
        if body.tell() + len(chunk) > MAX_IMAGE_BYTES:
            return None
        body.write(chunk)
    return body.getvalue()


def is_decodable_photo(content: bytes, media_type: str, size: str) -> bool:
    try:
        with Image.open(BytesIO(content), formats=[IMAGE_FORMATS[media_type]]) as image:
            if max(image.size) > {"thumb": 400, "full": 2048}[size] or getattr(
                image, "is_animated", False
            ):
                return False
            image.load()
    except (KeyError, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return False
    return True


@router.put(
    "/photos/image/{size}",
    summary="내 사진 이미지 업로드",
    status_code=204,
    response_class=Response,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                mime: {"schema": {"type": "string", "format": "binary"}} for mime in IMAGE_FORMATS
            },
        }
    },
    responses={
        **dict.fromkeys((401, 403, 404, 409, 412, 413, 415, 500, 503), {"model": ErrorBody}),
        422: {"model": ValidationErrorBody},
    },
)
def put_photo_image(
    request: Request,
    size: Literal["thumb", "full"],
    photo_id: Annotated[str, Query(alias="id", min_length=1, pattern=r"^[^/\x00]+$")],
    uploaded_at: Annotated[AwareDatetime, Query(alias="uploadedAt")],
    content: Annotated[bytes | None, Depends(read_limited_image)],
    token: SessionToken,
    expected_user_id: Annotated[UUID | None, Header(alias="X-User-Id")] = None,
) -> Response:
    if different_origin(request):
        return JSONResponse({"code": "ORIGIN_MISMATCH", "message": "다른 출처의 요청이에요."}, 403)
    with open_photo_service_for_session(token, expected_user_id) as service:
        if isinstance(service, JSONResponse):
            return service
        if content is None:
            return JSONResponse(
                {"code": "IMAGE_TOO_LARGE", "message": "1 MiB까지 올릴 수 있어요."}, 413
            )
        media_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
        if not is_decodable_photo(content, media_type, size):
            return JSONResponse(
                {"code": "INVALID_IMAGE", "message": "이미지 형식이나 크기를 확인해 주세요."}, 415
            )
        try:
            result = service.store_image(photo_id, size, uploaded_at, content, media_type)
        except PhotoStorageUnavailable:
            return JSONResponse(
                {
                    "code": "PHOTO_STORAGE_UNAVAILABLE",
                    "message": "이미지 저장소를 사용할 수 없어요.",
                },
                503,
            )
    if result is ImageUploadResult.STORED:
        return Response(status_code=204, headers={"Cache-Control": "no-store"})
    status, code, message = {
        ImageUploadResult.NOT_FOUND: (404, "PHOTO_NOT_FOUND", "내 사진 목록에 없는 사진이에요."),
        ImageUploadResult.CHANGED: (412, "PHOTO_CHANGED", "같은 ID로 새 사진이 등록됐어요."),
        ImageUploadResult.NOT_UPLOADABLE: (
            409,
            "PHOTO_NOT_UPLOADABLE",
            "직접 올린 사진만 바꿀 수 있어요.",
        ),
    }[result]
    return JSONResponse({"code": code, "message": message}, status)
