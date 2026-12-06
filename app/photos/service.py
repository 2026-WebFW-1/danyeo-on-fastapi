from dataclasses import dataclass
from datetime import datetime
from enum import Enum, auto
from uuid import UUID

from app.photos.dto import (
    ConflictingPhotoDTO,
    PhotoListing,
    PhotoToSave,
    StoredPhotoDTO,
    UploadCandidate,
)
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

    def save_photos(
        self, photos: tuple[PhotoToSave, ...], upload_id: UUID | None
    ) -> list[StoredPhotoDTO | ConflictingPhotoDTO]:
        self.repository.lock_owner_for_photo_write()
        by_id = {}
        by_file = {}
        # 후보는 등록 순서다. 같은 파일의 과거 중복 행에서는 첫 사진을 사용한다.
        for candidate in self.repository.find_existing_photos_for_upload(photos):
            by_id[candidate.id] = candidate
            by_file.setdefault((candidate.file_name, candidate.taken_at), candidate)

        inserts = []
        recovered = {}
        results = []
        owner = self.repository.owner
        for photo in photos:
            key = (photo.file_name, photo.taken_at)
            candidate = by_id.get(photo.id)
            if candidate and not candidate.matches_metadata(photo):
                results.append(ConflictingPhotoDTO(input_id=photo.id))
                continue
            candidate = candidate or by_file.get(key)
            stored_id = candidate.id if candidate else photo.id
            upload_key = f"photos:{owner}/{stored_id}"
            if candidate is None:
                created = True
                candidate = UploadCandidate(
                    id=photo.id,
                    file_name=photo.file_name,
                    taken_at=photo.taken_at,
                    utc_offset=photo.utc_offset,
                    lat=photo.lat,
                    lng=photo.lng,
                    file_key=upload_key if photo.has_image else None,
                    created_by_upload=upload_id,
                    sizes=[],
                )
                by_id[photo.id] = by_file[key] = candidate
                inserts.append(candidate)
            else:
                created = (
                    upload_id is not None
                    and candidate.created_by_upload == upload_id
                    and candidate.id == photo.id
                )

            if photo.has_image and candidate.file_key is None:
                candidate.file_key = upload_key
                recovered[candidate.id] = upload_key
            can_upload = photo.has_image and candidate.file_key == upload_key
            missing = [
                size for size in ("full", "thumb") if can_upload and size not in candidate.sizes
            ]
            results.append(
                StoredPhotoDTO(
                    input_id=photo.id,
                    status="created" if created else "existing",
                    photo_id=candidate.id,
                    missing_sizes=tuple(missing),
                )
            )
        self.repository.insert_photos_and_restore_file_keys(inserts, recovered)
        return results
