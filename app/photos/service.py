from dataclasses import dataclass
from datetime import datetime
from enum import Enum, auto

from app.photos.dto import PhotoListing
from app.photos.repository import PhotoRepository


class DeleteResult(Enum):
    DELETED = auto()
    NOT_FOUND = auto()
    CHANGED = auto()
    REJECTED = auto()


@dataclass(frozen=True)
class PhotoService:
    repository: PhotoRepository

    def list_photos(self) -> PhotoListing:
        return PhotoListing(self.repository.owner, self.repository.list_owner_photos())

    def delete_photo(self, photo_id: str, uploaded_at: datetime | None) -> DeleteResult:
        self.repository.lock_owner_for_photo_write()
        stored_uploaded_at = self.repository.select_uploaded_at_for_update(photo_id)
        if stored_uploaded_at is None:
            return DeleteResult.NOT_FOUND
        if uploaded_at is not None and uploaded_at != stored_uploaded_at:
            return DeleteResult.CHANGED
        if self.repository.delete_by_photo_id(photo_id):
            return DeleteResult.DELETED
        return DeleteResult.REJECTED
