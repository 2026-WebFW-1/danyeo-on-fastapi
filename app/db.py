from collections.abc import Iterator

import psycopg

from app.config import settings


def get_connection() -> Iterator[psycopg.Connection]:
    with psycopg.connect(settings.database_url, autocommit=True) as conn:
        yield conn
