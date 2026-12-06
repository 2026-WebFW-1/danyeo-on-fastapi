from dataclasses import dataclass
from datetime import datetime
from enum import Enum, auto

from app.photos.repository import PhotoRepository


class DeleteResult(Enum):
    DELETED = auto()
    NOT_FOUND = auto()
    CHANGED = auto()
    REJECTED = auto()


@dataclass(frozen=True)
class PhotoService:
    repository: PhotoRepository

    def delete(self, photo_id: str, uploaded_at: datetime | None) -> DeleteResult:
        self.repository.lock_owner()
        current = self.repository.locked_upload_time(photo_id)
        if current is None:
            return DeleteResult.NOT_FOUND
        if uploaded_at is not None and uploaded_at != current:
            return DeleteResult.CHANGED
        if self.repository.remove(photo_id):
            return DeleteResult.DELETED
        return DeleteResult.REJECTED
