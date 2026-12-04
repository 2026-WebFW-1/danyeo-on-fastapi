import psycopg
from fastapi import FastAPI, Response, status

from app import photos
from app.config import settings

app = FastAPI(title="danyeo-on-fastapi")
app.include_router(photos.router)


@app.get("/health/live")
def live() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready")
def ready(response: Response) -> dict[str, str]:
    try:
        with psycopg.connect(settings.database_url, connect_timeout=2) as conn:
            conn.execute("select 1")
    except psycopg.OperationalError:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unavailable", "db": "down"}
    return {"status": "ok", "db": "up"}
