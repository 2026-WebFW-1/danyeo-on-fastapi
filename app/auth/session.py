import hashlib
from contextlib import contextmanager
from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import Depends, Request
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyCookie
from psycopg.rows import dict_row

from app.config import settings

SESSION_COOKIE = "session"
SessionToken = Annotated[str | None, Depends(APIKeyCookie(name=SESSION_COOKIE, auto_error=False))]


def different_origin(request: Request) -> bool:
    origin = request.headers.get("origin")
    return origin is not None and origin != str(request.url.replace(path="", query="", fragment=""))


def session_token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def session_account(conn: psycopg.Connection, token: str):
    return conn.execute(
        """
        select u.id, u.name, u.email
        from sessions s join users u on u.id = s.user_id
        where s.token_hash = %s and s.expires_at > now()
        """,
        (session_token_hash(token),),
    ).fetchone()


@contextmanager
def account_session(token: str | None, expected_user_id: UUID | None):
    if not token:
        yield unauthenticated()
        return
    with psycopg.connect(settings.database_url, connect_timeout=3, row_factory=dict_row) as conn:
        account = session_account(conn, token)
        if account is None:
            yield unauthenticated()
        elif expected_user_id is not None and expected_user_id != account["id"]:
            yield JSONResponse(
                {"code": "SESSION_USER_CHANGED", "message": "로그인한 계정이 바뀌었어요."},
                status_code=409,
                headers={"Cache-Control": "no-store"},
            )
        else:
            yield conn, account["id"]


def unauthenticated() -> JSONResponse:
    return JSONResponse(
        {"code": "UNAUTHENTICATED", "message": "로그인이 필요해요."},
        status_code=401,
        headers={"Cache-Control": "no-store"},
    )
