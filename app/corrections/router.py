from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, Request, Response
from fastapi.responses import JSONResponse

from app.auth.session import SessionToken, account_session, different_origin
from app.conditional import conditional_list_response
from app.corrections.inputs import AnchorMoveInput, CorrectionInput, ResourceId
from app.corrections.models import Correction, correction_list
from app.corrections.repository import CorrectionRepository
from app.corrections.save import CorrectionSaveRejected, save_correction
from app.corrections.service import (
    AnchorMoveRejected,
    delete_correction,
    list_corrections,
    move_correction_anchor,
)
from app.errors import ErrorBody, ValidationErrorBody

router = APIRouter(tags=["보정"])


@router.get(
    "/corrections",
    summary="내 보정 목록을 적용 순서대로 조회",
    response_model=list[Correction],
    responses={
        304: {"description": "현재 계정의 보정 목록이 바뀌지 않음"},
        401: {"model": ErrorBody, "description": "세션이 없거나 만료됨"},
        409: {"model": ErrorBody, "description": "요청을 시작한 계정이 바뀜"},
        422: {"model": ValidationErrorBody, "description": "계정 ID 형식 오류"},
        500: {"model": ErrorBody, "description": "서버 처리 실패"},
        503: {"model": ErrorBody, "description": "DB 연결 불가"},
    },
)
def get_corrections(
    token: SessionToken,
    expected_user_id: Annotated[UUID | None, Header(alias="X-User-Id")] = None,
    if_none_match: Annotated[str | None, Header()] = None,
) -> Response:
    with account_session(token, expected_user_id) as session:
        if isinstance(session, JSONResponse):
            return session
        connection, owner = session
        corrections = list_corrections(CorrectionRepository(connection, owner))
    return conditional_list_response(owner, correction_list.dump_json(corrections), if_none_match)


@router.put(
    "/corrections/{id}",
    summary="내 사진의 보정 저장",
    response_model=Correction,
    status_code=201,
    responses={
        200: {"model": Correction, "description": "이미 저장된 보정"},
        401: {"model": ErrorBody, "description": "세션이 없거나 만료됨"},
        403: {"model": ErrorBody, "description": "다른 출처의 브라우저 요청"},
        404: {"model": ErrorBody, "description": "내 사진 목록에 대상이 없음"},
        409: {"model": ErrorBody, "description": "계정 변경 또는 같은 ID에 다른 입력"},
        410: {"model": ErrorBody, "description": "이 요청으로 저장한 보정이 삭제됨"},
        422: {"model": ValidationErrorBody, "description": "보정 유형이나 입력값 오류"},
        500: {"model": ErrorBody, "description": "서버 처리 실패"},
        503: {"model": ErrorBody, "description": "DB 연결 또는 쓰기 불가"},
    },
)
def put_correction(
    id: ResourceId,
    payload: CorrectionInput,
    request: Request,
    response: Response,
    token: SessionToken,
    expected_user_id: Annotated[UUID | None, Header(alias="X-User-Id")] = None,
):
    if different_origin(request):
        return JSONResponse(
            {"code": "ORIGIN_MISMATCH", "message": "이 주소에서는 보정을 저장할 수 없어요."},
            status_code=403,
        )
    try:
        with account_session(token, expected_user_id) as session:
            if isinstance(session, JSONResponse):
                return session
            saved, created = save_correction(CorrectionRepository(*session), id, payload)
    except CorrectionSaveRejected as error:
        (code,) = error.args
        status, message = {
            "CORRECTION_ID_CONFLICT": (409, "이 ID에 다른 보정이 있어요."),
            "CORRECTION_REMOVED": (410, "이 요청으로 저장한 보정은 이미 지워졌어요."),
            "PHOTO_NOT_FOUND": (404, "내 사진 목록에 없는 사진이에요."),
        }[code]
        return JSONResponse({"code": code, "message": message}, status_code=status)
    response.status_code = 201 if created else 200
    response.headers["Cache-Control"] = "no-store"
    return saved


@router.delete(
    "/corrections/{id}",
    summary="내 보정 한 건 해제",
    status_code=204,
    response_class=Response,
    responses={
        401: {"model": ErrorBody, "description": "세션이 없거나 만료됨"},
        403: {"model": ErrorBody, "description": "다른 출처의 브라우저 요청"},
        409: {"model": ErrorBody, "description": "요청을 시작한 계정이 바뀜"},
        422: {"model": ValidationErrorBody, "description": "보정 또는 계정 ID 형식 오류"},
        500: {"model": ErrorBody, "description": "서버 처리 실패"},
        503: {"model": ErrorBody, "description": "DB 연결 또는 쓰기 불가"},
    },
)
def delete_own_correction(
    id: ResourceId,
    request: Request,
    token: SessionToken,
    expected_user_id: Annotated[UUID | None, Header(alias="X-User-Id")] = None,
) -> Response:
    if different_origin(request):
        return JSONResponse(
            {"code": "ORIGIN_MISMATCH", "message": "이 주소에서는 보정을 해제할 수 없어요."},
            status_code=403,
        )
    with account_session(token, expected_user_id) as session:
        if isinstance(session, JSONResponse):
            return session
        delete_correction(CorrectionRepository(*session), id)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.patch(
    "/corrections/{id}/anchors",
    summary="사진 삭제 전 분할·병합 기준 옮기기",
    status_code=204,
    response_class=Response,
    responses={
        401: {"model": ErrorBody, "description": "세션이 없거나 만료됨"},
        403: {"model": ErrorBody, "description": "다른 출처의 브라우저 요청"},
        404: {"model": ErrorBody, "description": "내 보정 또는 도착 사진이 없음"},
        409: {"model": ErrorBody, "description": "계정 변경 또는 기준 사진 충돌"},
        422: {"model": ValidationErrorBody, "description": "ID 또는 이동 입력 오류"},
        500: {"model": ErrorBody, "description": "서버 처리 실패"},
        503: {"model": ErrorBody, "description": "DB 연결 또는 쓰기 불가"},
    },
)
def patch_correction_anchors(
    id: ResourceId,
    payload: AnchorMoveInput,
    request: Request,
    token: SessionToken,
    expected_user_id: Annotated[UUID | None, Header(alias="X-User-Id")] = None,
) -> Response:
    if different_origin(request):
        return JSONResponse(
            {"code": "ORIGIN_MISMATCH", "message": "이 주소에서는 보정 기준을 옮길 수 없어요."},
            status_code=403,
        )
    try:
        with account_session(token, expected_user_id) as session:
            if isinstance(session, JSONResponse):
                return session
            move_correction_anchor(CorrectionRepository(*session), id, payload)
    except AnchorMoveRejected as error:
        (code,) = error.args
        status, message = {
            "CORRECTION_NOT_FOUND": (404, "내 목록에 없는 보정이에요."),
            "PHOTO_NOT_FOUND": (404, "내 목록에 없는 도착 사진이에요."),
            "CORRECTION_ANCHOR_CONFLICT": (409, "현재 보정에서는 이 기준을 옮길 수 없어요."),
        }[code]
        return JSONResponse({"code": code, "message": message}, status_code=status)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
