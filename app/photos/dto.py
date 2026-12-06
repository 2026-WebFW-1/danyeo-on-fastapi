from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID


@dataclass(frozen=True, slots=True)
class RegisteredPhotoFile:
    uploaded_at: datetime
    file_key: str | None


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


@dataclass(frozen=True, slots=True)
class PhotoToSave:
    id: str
    file_name: str
    taken_at: datetime | None
    utc_offset: str | None
    lat: float | None
    lng: float | None
    has_image: bool


@dataclass(frozen=True, slots=True)
class StoredPhotoDTO:
    input_id: str
    status: Literal["created", "existing"]
    photo_id: str
    uploaded_at: datetime
    missing_sizes: tuple[Literal["full", "thumb"], ...]


@dataclass(frozen=True, slots=True)
class ConflictingPhotoDTO:
    input_id: str


@dataclass
class UploadCandidate:
    id: str
    file_name: str
    taken_at: datetime | None
    utc_offset: str | None
    lat: float | None
    lng: float | None
    file_key: str | None
    created_by_upload: UUID | None
    uploaded_at: datetime
    sizes: list[str]

    def matches_metadata(self, photo: PhotoToSave) -> bool:
        return (self.file_name, self.taken_at, self.utc_offset, self.lat, self.lng) == (
            photo.file_name,
            photo.taken_at,
            photo.utc_offset,
            photo.lat,
            photo.lng,
        )
