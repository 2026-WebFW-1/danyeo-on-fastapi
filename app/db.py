from collections.abc import Iterator
from typing import Annotated

import psycopg
from fastapi import Depends
from psycopg.rows import dict_row

from app.config import settings


def get_db() -> Iterator[psycopg.Connection]:
    with psycopg.connect(settings.database_url, row_factory=dict_row, connect_timeout=3) as conn:
        yield conn


# 응답을 보내기 전에 트랜잭션을 끝내야 커밋 실패를 성공으로 알리지 않는다.
DB = Annotated[psycopg.Connection, Depends(get_db, scope="function")]
