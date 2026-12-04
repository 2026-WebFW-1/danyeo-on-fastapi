from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.auth.router import router as auth_router
from app.errors import register_errors
from app.health.router import router as health_router

app = FastAPI(title="danyeo-on-fastapi")
register_errors(app)
app.include_router(health_router)
app.include_router(auth_router)


@app.middleware("http")
async def check_browser_origin(request: Request, call_next):
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        origin = request.headers.get("origin")
        request_origin = str(request.url.replace(path="", query="", fragment=""))
        if origin is not None and origin != request_origin:
            return JSONResponse(
                {"code": "ORIGIN_MISMATCH", "message": "이 주소에서는 변경할 수 없어요."},
                status_code=403,
            )
    return await call_next(request)
