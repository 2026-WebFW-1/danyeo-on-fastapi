import psycopg
from fastapi import APIRouter, Response, status

from app.config import settings

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
def ready(response: Response) -> dict[str, str]:
    try:
        with psycopg.connect(settings.database_url, connect_timeout=2) as conn:
            conn.execute("select 1")
    except psycopg.OperationalError:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unavailable", "db": "down"}
    return {"status": "ok", "db": "up"}
