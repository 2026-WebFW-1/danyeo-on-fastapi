from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

ResourceId = Annotated[str, Field(min_length=1, pattern=r"^[^/\x00]+$")]


class SinglePhotoInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    photo_id: ResourceId

    @property
    def target_photo_ids(self):
        return [self.photo_id]


class RenameInput(SinglePhotoInput):
    type: Literal["rename"]
    photo_id: ResourceId = Field(alias="anchorPhotoId")
    name: str = Field(min_length=1, max_length=100, pattern=r"^[^\x00]+$")


class ExcludeInput(SinglePhotoInput):
    type: Literal["exclude"]
    photo_id: ResourceId = Field(alias="photoId")


class ModeInput(SinglePhotoInput):
    type: Literal["mode"]
    photo_id: ResourceId = Field(alias="fromPhotoId")
    mode: Literal["flight", "train", "car"]


class SplitInput(SinglePhotoInput):
    type: Literal["split"]
    photo_id: ResourceId = Field(alias="beforePhotoId")


class PhotoGroupInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_photo_ids: list[ResourceId] = Field(alias="photoIds", min_length=1)

    @model_validator(mode="after")
    def reject_duplicate_photo_ids(self) -> Self:
        if len(set(self.target_photo_ids)) != len(self.target_photo_ids):
            raise ValueError("사진 ID가 중복됐어요.")
        return self


class TransitInput(PhotoGroupInput):
    type: Literal["transit"]


class MergeInput(PhotoGroupInput):
    type: Literal["merge"]
    target_photo_ids: list[ResourceId] = Field(alias="photoIds", min_length=2, max_length=2)


class HomeInput(PhotoGroupInput):
    type: Literal["home"]
    target_photo_ids: list[ResourceId] = Field(alias="photoIds", min_length=1, max_length=1)


class PlaceInput(PhotoGroupInput):
    type: Literal["place"]
    target_photo_ids: list[ResourceId] = Field(alias="photoIds", min_length=2)


type CorrectionInput = Annotated[
    RenameInput
    | ExcludeInput
    | ModeInput
    | SplitInput
    | TransitInput
    | MergeInput
    | HomeInput
    | PlaceInput,
    Field(discriminator="type"),
]
