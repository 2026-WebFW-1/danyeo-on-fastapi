import hashlib
import secrets
from datetime import timedelta
from typing import Annotated
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Cookie, Depends, Header, Request, Response
from pydantic import BaseModel, EmailStr, Field, SecretStr

from app.config import settings
from app.db import DB
from app.errors import ApiError, ErrorBody, ValidationErrorBody

router = APIRouter(
    tags=["인증"],
    responses={
        422: {"model": ValidationErrorBody, "description": "입력값 오류"},
        500: {"model": ErrorBody, "description": "서버 처리 실패"},
        503: {"model": ErrorBody, "description": "DB 연결 또는 쓰기 불가"},
    },
)
ORIGIN_ERROR = {"model": ErrorBody, "description": "다른 출처의 브라우저 요청"}
SESSION_COOKIE = "session"
hasher = PasswordHasher()
# 가입하지 않은 이메일도 기존 계정과 같은 Argon2 검증을 거친다.
dummy_hash = hasher.hash(secrets.token_urlsafe(32))


class LoginInput(BaseModel):
    email: EmailStr
    password: SecretStr = Field(min_length=1, max_length=128)


class SignupInput(BaseModel):
    email: EmailStr
    password: SecretStr = Field(min_length=12, max_length=128)
    name: str | None = Field(default=None, max_length=100, pattern=r"^[^\x00]*$")


class AuthUser(BaseModel):
    id: UUID
    name: str


SessionCookie = Annotated[str | None, Cookie(alias=SESSION_COOKIE)]
ExpectedUser = Annotated[str | None, Header(alias="X-User-Id")]


def session_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def public_user(row: dict) -> AuthUser:
    return AuthUser(id=row["id"], name=(row["name"] or "").strip() or row["email"].split("@")[0])


def session_user(
    request: Request, conn: DB, session: SessionCookie = None, expected: ExpectedUser = None
) -> AuthUser | None:
    if not session:
        return None
    row = conn.execute(
        """
        select u.id, u.email, u.name
        from sessions s join users u on u.id = s.user_id
        where s.token_hash = %s and s.expires_at > now()
        """,
        (session_hash(session),),
    ).fetchone()
    if row is None:
        return None
    if request.method not in {"GET", "HEAD", "OPTIONS"} and expected not in (None, str(row["id"])):
        raise ApiError(409, "SESSION_USER_CHANGED", "작업하는 동안 로그인한 계정이 바뀌었어요.")
    return public_user(row)


OptionalUser = Annotated[AuthUser | None, Depends(session_user)]


def get_current_user(user: OptionalUser) -> AuthUser:
    if user is None:
        raise ApiError(401, "UNAUTHENTICATED", "로그인이 필요해요.")
    return user


CurrentUser = Annotated[AuthUser, Depends(get_current_user)]


@router.post(
    "/auth/login",
    responses={401: {"model": ErrorBody, "description": "로그인 정보 불일치"}, 403: ORIGIN_ERROR},
)
def login(
    payload: LoginInput, conn: DB, response: Response, session: SessionCookie = None
) -> AuthUser:
    row = conn.execute(
        "select id, email, name, password_hash from users where lower(email) = lower(%s)",
        (payload.email,),
    ).fetchone()
    try:
        matches = hasher.verify(
            row["password_hash"] if row else dummy_hash, payload.password.get_secret_value()
        )
    except VerifyMismatchError:
        matches = False
    if not matches or row is None:
        raise ApiError(401, "INVALID_CREDENTIALS", "이메일 또는 비밀번호가 맞지 않아요.")

    token = secrets.token_urlsafe(32)
    if session:
        conn.execute("delete from sessions where token_hash = %s", (session_hash(session),))
    conn.execute(
        "insert into sessions (token_hash, user_id, expires_at) values (%s, %s, now() + %s)",
        (session_hash(token), row["id"], timedelta(seconds=settings.session_ttl_seconds)),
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
    return public_user(row)


@router.get("/me", responses={401: {"model": ErrorBody, "description": "유효한 세션 없음"}})
def me(user: CurrentUser, response: Response) -> AuthUser:
    response.headers["Cache-Control"] = "no-store"
    return user


@router.post(
    "/auth/logout",
    status_code=204,
    responses={403: ORIGIN_ERROR, 409: {"model": ErrorBody, "description": "로그인한 계정 변경"}},
)
def logout(user: OptionalUser, conn: DB, response: Response, session: SessionCookie = None) -> None:
    if user is not None and session:
        conn.execute("delete from sessions where token_hash = %s", (session_hash(session),))
    # 늦게 도착한 로그아웃 응답이 다른 탭의 새 로그인 쿠키를 지우지 않게 한다.
    response.headers["Cache-Control"] = "no-store"


@router.post(
    "/auth/signup",
    summary="공개 회원 가입",
    status_code=204,
    responses={
        204: {"description": "신규·기존 이메일 모두 본문 없이 응답합니다. 로그인은 별도입니다."},
        403: ORIGIN_ERROR,
    },
)
def signup(payload: SignupInput, conn: DB, response: Response) -> None:
    password_hash = hasher.hash(payload.password.get_secret_value())
    conn.execute(
        """
        insert into users (email, name, password_hash) values (%s, %s, %s)
        on conflict (lower(email)) do nothing
        """,
        (payload.email, (payload.name or "").strip() or None, password_hash),
    )
    response.headers["Cache-Control"] = "no-store"
