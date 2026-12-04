import psycopg
from argon2 import PasswordHasher
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, EmailStr, Field, SecretStr

from app.config import settings
from app.errors import ErrorBody, ValidationErrorBody

router = APIRouter(tags=["인증"])
hasher = PasswordHasher()


class SignupInput(BaseModel):
    email: EmailStr
    password: SecretStr = Field(min_length=12, max_length=128)
    name: str | None = Field(default=None, max_length=100, pattern=r"^[^\x00]*$")


@router.post(
    "/auth/signup",
    summary="공개 회원 가입",
    status_code=204,
    responses={
        204: {"description": "최초·중복 가입 모두 본문과 세션 쿠키 없이 응답합니다."},
        403: {"model": ErrorBody, "description": "다른 출처의 브라우저 요청"},
        422: {"model": ValidationErrorBody, "description": "입력값 오류"},
        500: {"model": ErrorBody, "description": "서버 처리 실패"},
        503: {"model": ErrorBody, "description": "DB 연결 또는 쓰기 불가"},
    },
)
def signup(payload: SignupInput, request: Request) -> Response:
    origin = request.headers.get("origin")
    if origin is not None and origin != str(request.url.replace(path="", query="", fragment="")):
        return JSONResponse(
            {"code": "ORIGIN_MISMATCH", "message": "이 주소에서는 가입할 수 없어요."},
            status_code=403,
        )

    name = (payload.name or "").strip() or None
    password_hash = hasher.hash(payload.password.get_secret_value())
    with psycopg.connect(settings.database_url, connect_timeout=3) as conn:
        conn.execute(
            """
            insert into users (email, name, password_hash) values (%s, %s, %s)
            on conflict (lower(email)) do nothing
            """,
            (payload.email, name, password_hash),
        )
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
