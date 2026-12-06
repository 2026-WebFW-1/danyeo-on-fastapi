from uuid import UUID

from pydantic import AwareDatetime, BaseModel, NaiveDatetime, TypeAdapter

from app.photos.dto import PhotoDTO


class ImageSizes(BaseModel):
    full: bool
    thumb: bool


class Photo(BaseModel):
    id: str
    ownerId: UUID
    fileName: str
    fileKey: str | None
    takenAt: NaiveDatetime | None
    offset: str | None
    lat: float | None
    lng: float | None
    uploadedAt: AwareDatetime
    images: ImageSizes

    @classmethod
    def from_dto(cls, photo: PhotoDTO) -> "Photo":
        return cls(
            id=photo.id,
            ownerId=photo.owner_id,
            fileName=photo.file_name,
            fileKey=photo.file_key,
            takenAt=photo.taken_at,
            offset=photo.utc_offset,
            lat=photo.lat,
            lng=photo.lng,
            uploadedAt=photo.uploaded_at,
            images=ImageSizes(full=photo.full, thumb=photo.thumb),
        )


photo_list = TypeAdapter(list[Photo])
