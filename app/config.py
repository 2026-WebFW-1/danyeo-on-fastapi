from pathlib import Path

from pydantic import PositiveInt
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT_DIR / ".env")

    database_url: str
    photo_s3_endpoint: str | None = None
    session_cookie_secure: bool = True
    session_ttl_seconds: PositiveInt = 7 * 24 * 60 * 60


settings = Settings()
