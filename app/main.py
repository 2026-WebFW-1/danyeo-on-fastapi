from fastapi import FastAPI

from app.auth.router import router as auth_router
from app.errors import register_errors
from app.health.router import router as health_router

app = FastAPI(title="danyeo-on-fastapi")
register_errors(app)
app.include_router(health_router)
app.include_router(auth_router)
