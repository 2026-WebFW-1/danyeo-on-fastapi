from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, Response
from fastapi.responses import JSONResponse

from app.auth.session import SessionToken, account_session
from app.conditional import conditional_list_response
from app.corrections.models import Correction, correction_list
from app.corrections.repository import CorrectionRepository
from app.corrections.service import list_corrections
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
