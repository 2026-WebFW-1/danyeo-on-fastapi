import hashlib
from typing import Annotated

import psycopg
from fastapi import Depends
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyCookie

SESSION_COOKIE = "session"
SessionToken = Annotated[str | None, Depends(APIKeyCookie(name=SESSION_COOKIE, auto_error=False))]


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


def unauthenticated() -> JSONResponse:
    return JSONResponse(
        {"code": "UNAUTHENTICATED", "message": "로그인이 필요해요."},
        status_code=401,
        headers={"Cache-Control": "no-store"},
    )
