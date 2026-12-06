from fastapi import FastAPI

from app.auth.router import router as auth_router
from app.corrections.router import router as corrections_router
from app.errors import register_errors
from app.health.router import router as health_router
from app.photos.create import router as photo_create_router
from app.photos.delete import router as photo_delete_router
from app.photos.image import router as photo_image_router
from app.photos.router import router as photos_router
from app.photos.upload import router as photo_upload_router

app = FastAPI(title="danyeo-on-fastapi")
register_errors(app)
app.include_router(health_router)
app.include_router(auth_router)
app.include_router(corrections_router)
app.include_router(photos_router)
app.include_router(photo_create_router)
app.include_router(photo_delete_router)
app.include_router(photo_image_router)
app.include_router(photo_upload_router)
