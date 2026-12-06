from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True, slots=True)
class PhotoDTO:
    id: str
    owner_id: UUID
    file_name: str
    file_key: str | None
    taken_at: datetime | None
    utc_offset: str | None
    lat: float | None
    lng: float | None
    uploaded_at: datetime
    full: bool
    thumb: bool


@dataclass(frozen=True, slots=True)
class PhotoListing:
    owner: UUID
    photos: tuple[PhotoDTO, ...]
