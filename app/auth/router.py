import hashlib
import secrets
from datetime import timedelta
from uuid import UUID

import psycopg
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from pydantic import BaseModel, EmailStr, Field, SecretStr

from app.config import settings
from app.errors import ErrorBody, ValidationErrorBody

router = APIRouter(tags=["인증"])
hasher = PasswordHasher()
unknown_account_hash = hasher.hash(secrets.token_urlsafe(32))
SESSION_COOKIE = "session"


class SignupInput(BaseModel):
    email: EmailStr
    password: SecretStr = Field(min_length=12, max_length=128)
    name: str | None = Field(default=None, max_length=100, pattern=r"^[^\x00]*$")


class LoginInput(BaseModel):
    email: EmailStr
    password: SecretStr = Field(min_length=1, max_length=128)


class AuthUser(BaseModel):
    id: UUID
    name: str


def different_origin(request: Request) -> bool:
    origin = request.headers.get("origin")
    return origin is not None and origin != str(request.url.replace(path="", query="", fragment=""))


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
    if different_origin(request):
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


@router.post(
    "/auth/login",
    summary="로그인",
    response_model=AuthUser,
    responses={
        401: {"model": ErrorBody, "description": "로그인 정보 불일치"},
        403: {"model": ErrorBody, "description": "다른 출처의 브라우저 요청"},
        422: {"model": ValidationErrorBody, "description": "입력값 오류"},
        500: {"model": ErrorBody, "description": "서버 처리 실패"},
        503: {"model": ErrorBody, "description": "DB 연결 또는 쓰기 불가"},
    },
)
def login(payload: LoginInput, request: Request, response: Response) -> AuthUser | JSONResponse:
    if different_origin(request):
        return JSONResponse(
            {"code": "ORIGIN_MISMATCH", "message": "이 주소에서는 로그인할 수 없어요."},
            status_code=403,
        )

    with psycopg.connect(settings.database_url, connect_timeout=3, row_factory=dict_row) as conn:
        user = conn.execute(
            "select id, email, name, password_hash from users where lower(email) = lower(%s)",
            (payload.email,),
        ).fetchone()
        password_hash = user["password_hash"] if user else unknown_account_hash
        try:
            matches = hasher.verify(password_hash, payload.password.get_secret_value())
        except VerifyMismatchError:
            matches = False
        if not matches or user is None:
            return JSONResponse(
                {"code": "INVALID_CREDENTIALS", "message": "이메일 또는 비밀번호가 맞지 않아요."},
                status_code=401,
            )

        previous_token = request.cookies.get(SESSION_COOKIE)
        if previous_token:
            conn.execute(
                "delete from sessions where token_hash = %s",
                (hashlib.sha256(previous_token.encode()).digest(),),
            )
        token = secrets.token_urlsafe(32)
        conn.execute(
            "insert into sessions (token_hash, user_id, expires_at) values (%s, %s, now() + %s)",
            (
                hashlib.sha256(token.encode()).digest(),
                user["id"],
                timedelta(seconds=settings.session_ttl_seconds),
            ),
        )

    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=settings.session_ttl_seconds,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store"
    return AuthUser(id=user["id"], name=user["name"] or user["email"].split("@", 1)[0])
