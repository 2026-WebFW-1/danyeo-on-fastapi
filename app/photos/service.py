from dataclasses import dataclass
from datetime import UTC, datetime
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
from app.photos.storage import write_image_by_content_hash


class DeleteResult(Enum):
    DELETED = auto()
    NOT_FOUND = auto()
    CHANGED = auto()
    REJECTED = auto()


class ImageUploadResult(Enum):
    STORED = auto()
    NOT_FOUND = auto()
    CHANGED = auto()
    NOT_UPLOADABLE = auto()


@dataclass(frozen=True)
class PhotoService:
    repository: PhotoRepository

    def find_image_object_key(self, photo_id: str, size: str) -> str | None:
        return self.repository.find_image_object_key(photo_id, size)

    def upload_file_key(self, photo_id: str) -> str:
        return f"photos:{self.repository.owner}/{photo_id}"

    def store_image(
        self, photo_id: str, size: str, uploaded_at: datetime, content: bytes, media_type: str
    ) -> ImageUploadResult:
        target = self.repository.select_uploaded_at_and_file_key_for_update(photo_id)
        if target is None:
            return ImageUploadResult.NOT_FOUND
        if target.uploaded_at != uploaded_at:
            return ImageUploadResult.CHANGED
        if target.file_key != self.upload_file_key(photo_id):
            return ImageUploadResult.NOT_UPLOADABLE
        object_key = write_image_by_content_hash(self.repository.owner, content, media_type)
        self.repository.register_image_object(photo_id, size, object_key)
        return ImageUploadResult.STORED

    def list_photos(self) -> PhotoListing:
        return PhotoListing(self.repository.owner, self.repository.list_owner_photos())

    def delete_photo(self, photo_id: str, uploaded_at: datetime | None) -> DeleteResult:
        self.repository.lock_owner_for_photo_write()
        target = self.repository.select_uploaded_at_and_file_key_for_update(photo_id)
        if target is None:
            return DeleteResult.NOT_FOUND
        if uploaded_at is not None and uploaded_at != target.uploaded_at:
            return DeleteResult.CHANGED
        if self.repository.delete_by_photo_id(photo_id):
            return DeleteResult.DELETED
        return DeleteResult.REJECTED

    def save_photos(
        self, photos: tuple[PhotoToSave, ...], upload_id: UUID | None
    ) -> list[StoredPhotoDTO | ConflictingPhotoDTO]:
        self.repository.lock_owner_for_photo_write()
        candidates_by_id = {}
        candidates_by_file_and_time = {}
        # 후보는 등록 순서다. 같은 파일의 과거 중복 행에서는 첫 사진을 사용한다.
        for candidate in self.repository.find_candidates_by_id_or_file_name(photos):
            candidates_by_id[candidate.id] = candidate
            candidates_by_file_and_time.setdefault(
                (candidate.file_name, candidate.taken_at), candidate
            )

        new_photos = []
        file_keys_to_fill = {}
        save_results = []
        for photo in photos:
            file_and_time = (photo.file_name, photo.taken_at)
            candidate = candidates_by_id.get(photo.id)
            if candidate and not candidate.matches_metadata(photo):
                save_results.append(ConflictingPhotoDTO(input_id=photo.id))
                continue
            candidate = candidate or candidates_by_file_and_time.get(file_and_time)
            stored_photo_id = candidate.id if candidate else photo.id
            upload_file_key = self.upload_file_key(stored_photo_id)
            if candidate is None:
                created_by_this_upload = True
                candidate = UploadCandidate(
                    id=photo.id,
                    file_name=photo.file_name,
                    taken_at=photo.taken_at,
                    utc_offset=photo.utc_offset,
                    lat=photo.lat,
                    lng=photo.lng,
                    file_key=upload_file_key if photo.has_image else None,
                    created_by_upload=upload_id,
                    uploaded_at=datetime.now(UTC),
                    sizes=[],
                )
                candidates_by_id[photo.id] = candidates_by_file_and_time[file_and_time] = candidate
                new_photos.append(candidate)
            else:
                created_by_this_upload = (
                    upload_id is not None
                    and candidate.created_by_upload == upload_id
                    and candidate.id == photo.id
                )

            if photo.has_image and candidate.file_key is None:
                candidate.file_key = upload_file_key
                file_keys_to_fill[candidate.id] = upload_file_key
            can_upload = photo.has_image and candidate.file_key == upload_file_key
            missing_sizes = [
                size for size in ("full", "thumb") if can_upload and size not in candidate.sizes
            ]
            save_results.append(
                StoredPhotoDTO(
                    input_id=photo.id,
                    status="created" if created_by_this_upload else "existing",
                    photo_id=candidate.id,
                    uploaded_at=candidate.uploaded_at,
                    missing_sizes=tuple(missing_sizes),
                )
            )
        self.repository.insert_photos_and_fill_missing_file_keys(new_photos, file_keys_to_fill)
        return save_results
