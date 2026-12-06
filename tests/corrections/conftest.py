import psycopg
import pytest

from app.config import settings


@pytest.fixture
def album(account):
    client, owner = account()
    with psycopg.connect(settings.database_url) as conn:
        conn.execute(
            "insert into photos (owner_id, id, file_name) select %s, id, id "
            "from unnest('{a,b,c}'::text[]) id",
            (owner,),
        )
    return client, owner
