from typing import Literal, Self
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    NaiveDatetime,
    TypeAdapter,
    model_validator,
)

from app.photos.dto import ConflictingPhotoDTO, PhotoDTO, PhotoToSave, StoredPhotoDTO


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


class PhotoInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, pattern=r"^[^/\x00]+$")
    fileName: str = Field(min_length=1, pattern=r"^[^\x00]+$")
    takenAt: NaiveDatetime | None = None
    offset: str | None = Field(default=None, pattern=r"^[+-](?:[01][0-9]|2[0-3]):[0-5][0-9]$")
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    hasImage: bool = False

    @model_validator(mode="after")
    def validate_coordinate_pair(self) -> Self:
        if (self.lat is None) != (self.lng is None):
            raise ValueError("위도와 경도를 함께 보내 주세요.")
        return self


class PhotoCollection(BaseModel):
    photos: list[PhotoInput]

    @model_validator(mode="after")
    def reject_duplicate_photo_ids(self) -> Self:
        if len({photo.id for photo in self.photos}) != len(self.photos):
            raise ValueError("한 요청의 사진 ID는 서로 달라야 해요.")
        return self

    def to_save_inputs(self) -> tuple[PhotoToSave, ...]:
        return tuple(
            PhotoToSave(
                id=photo.id,
                file_name=photo.fileName,
                taken_at=photo.takenAt,
                utc_offset=photo.offset,
                lat=photo.lat,
                lng=photo.lng,
                has_image=photo.hasImage,
            )
            for photo in self.photos
        )


class StoredPhoto(BaseModel):
    inputId: str
    status: Literal["created", "existing"]
    photoId: str
    uploadedAt: AwareDatetime
    missingSizes: list[Literal["full", "thumb"]]

    @classmethod
    def from_dto(cls, photo: StoredPhotoDTO) -> Self:
        return cls(
            inputId=photo.input_id,
            status=photo.status,
            photoId=photo.photo_id,
            uploadedAt=photo.uploaded_at,
            missingSizes=list(photo.missing_sizes),
        )


class PhotoConflict(BaseModel):
    inputId: str
    status: Literal["conflict"] = "conflict"

    @classmethod
    def from_dto(cls, conflict: ConflictingPhotoDTO) -> Self:
        return cls(inputId=conflict.input_id)
