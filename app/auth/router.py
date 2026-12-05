import hashlib
import secrets
from datetime import timedelta
from typing import Annotated
from uuid import UUID

import psycopg
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, Header, Request, Response
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyCookie
from psycopg.rows import dict_row
from pydantic import BaseModel, EmailStr, Field, SecretStr

from app.config import settings
from app.errors import ErrorBody, ValidationErrorBody

router = APIRouter(tags=["인증"])
hasher = PasswordHasher()
unknown_account_hash = hasher.hash(secrets.token_urlsafe(32))
SESSION_COOKIE = "session"
session_cookie = APIKeyCookie(name=SESSION_COOKIE, auto_error=False)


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

    @classmethod
    def from_account(cls, account: dict) -> "AuthUser":
        return cls(id=account["id"], name=account["name"] or account["email"].split("@", 1)[0])


def session_token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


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
                (session_token_hash(previous_token),),
            )
        token = secrets.token_urlsafe(32)
        conn.execute(
            "insert into sessions (token_hash, user_id, expires_at) values (%s, %s, now() + %s)",
            (
                session_token_hash(token),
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
    return AuthUser.from_account(user)


@router.post(
    "/auth/logout",
    summary="현재 브라우저 세션 종료",
    status_code=204,
    responses={
        204: {"description": "현재 세션이 종료됐거나 이미 만료되었습니다."},
        403: {"model": ErrorBody, "description": "다른 출처의 브라우저 요청"},
        409: {"model": ErrorBody, "description": "요청을 시작한 계정과 현재 세션의 계정이 다름"},
        422: {"model": ValidationErrorBody, "description": "계정 ID 형식 오류"},
        500: {"model": ErrorBody, "description": "서버 처리 실패"},
        503: {"model": ErrorBody, "description": "DB 연결 또는 쓰기 불가"},
    },
)
def logout(
    request: Request,
    token: Annotated[str | None, Depends(session_cookie)],
    expected_user_id: Annotated[UUID | None, Header(alias="X-User-Id")] = None,
) -> Response:
    if different_origin(request):
        return JSONResponse(
            {"code": "ORIGIN_MISMATCH", "message": "이 주소에서는 로그아웃할 수 없어요."},
            status_code=403,
        )

    if token:
        token_hash = session_token_hash(token)
        with psycopg.connect(settings.database_url, connect_timeout=3) as conn:
            session = conn.execute(
                "select user_id from sessions where token_hash = %s and expires_at > now()",
                (token_hash,),
            ).fetchone()
            if session:
                if expected_user_id is not None and session[0] != expected_user_id:
                    return JSONResponse(
                        {"code": "SESSION_USER_CHANGED", "message": "로그인한 계정이 바뀌었어요."},
                        status_code=409,
                    )
                conn.execute("delete from sessions where token_hash = %s", (token_hash,))

    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.get(
    "/me",
    summary="현재 로그인한 사용자",
    response_model=AuthUser,
    responses={
        401: {"model": ErrorBody, "description": "세션이 없거나 만료됨"},
        500: {"model": ErrorBody, "description": "서버 처리 실패"},
        503: {"model": ErrorBody, "description": "세션 저장소 연결 불가"},
    },
)
def me(
    response: Response, token: Annotated[str | None, Depends(session_cookie)]
) -> AuthUser | JSONResponse:
    if token:
        with psycopg.connect(
            settings.database_url, connect_timeout=3, row_factory=dict_row
        ) as conn:
            user = conn.execute(
                """
                select u.id, u.name, u.email
                from sessions s join users u on u.id = s.user_id
                where s.token_hash = %s and s.expires_at > now()
                """,
                (session_token_hash(token),),
            ).fetchone()
        if user is not None:
            response.headers["Cache-Control"] = "no-store"
            return AuthUser.from_account(user)

    return JSONResponse(
        {"code": "UNAUTHENTICATED", "message": "로그인이 필요해요."},
        status_code=401,
        headers={"Cache-Control": "no-store"},
    )
