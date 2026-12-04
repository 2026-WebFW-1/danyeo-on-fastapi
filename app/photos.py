from typing import Annotated, Literal, Self
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, ConfigDict, Field, NaiveDatetime, model_validator
from pydantic.alias_generators import to_camel

from app.db import get_connection

router = APIRouter(prefix="/photos", tags=["photos"])


class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class PhotoIn(CamelModel):
    id: str = Field(min_length=1, max_length=32)
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    file_name: str = Field(min_length=1, max_length=255)
    taken_at: NaiveDatetime | None = None
    utc_offset: str | None = Field(default=None, pattern=r"^[+-]\d{2}:\d{2}$")
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)

    @model_validator(mode="after")
    def lat_and_lng_go_together(self) -> Self:
        if (self.lat is None) != (self.lng is None):
            raise ValueError("lat과 lng는 함께 있거나 함께 없어야 합니다")
        return self


class SavePhotosRequest(CamelModel):
    photos: list[PhotoIn] = Field(min_length=1, max_length=500)


class PhotoResult(CamelModel):
    id: str
    status: Literal["saved", "duplicate", "conflict"]
    existing_id: str | None = None


class SavePhotosResponse(CamelModel):
    results: list[PhotoResult]


INSERT_PHOTO = """
    insert into photos (id, owner_id, content_hash, file_name, taken_at, utc_offset, lat, lng)
    values (%(id)s, %(owner_id)s, %(content_hash)s, %(file_name)s,
            %(taken_at)s, %(utc_offset)s, %(lat)s, %(lng)s)
    on conflict do nothing
    returning id
"""

FIND_SAME_FILE = "select id from photos where owner_id = %s and content_hash = %s"


@router.post("", response_model=SavePhotosResponse)
def save_photos(
    request: SavePhotosRequest,
    x_user_id: Annotated[UUID, Header()],
    conn: Annotated[psycopg.Connection, Depends(get_connection)],
) -> SavePhotosResponse:
    with conn.transaction():
        results = [save_photo(conn, x_user_id, photo) for photo in request.photos]
    return SavePhotosResponse(results=results)


def save_photo(conn: psycopg.Connection, owner_id: UUID, photo: PhotoIn) -> PhotoResult:
    inserted = conn.execute(INSERT_PHOTO, {**photo.model_dump(), "owner_id": owner_id}).fetchone()
    if inserted is not None:
        return PhotoResult(id=photo.id, status="saved")

    same_file = conn.execute(FIND_SAME_FILE, (owner_id, photo.content_hash)).fetchone()
    if same_file is None:
        return PhotoResult(id=photo.id, status="conflict")
    if same_file[0] == photo.id:
        return PhotoResult(id=photo.id, status="saved")
    return PhotoResult(id=photo.id, status="duplicate", existing_id=same_file[0])
