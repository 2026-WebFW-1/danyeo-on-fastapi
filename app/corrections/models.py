from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, Field, TypeAdapter


class CorrectionRecord(BaseModel):
    id: str
    createdAt: AwareDatetime


class RenameCorrection(CorrectionRecord):
    type: Literal["rename"]
    anchorPhotoId: str | None
    name: str


class ExcludeCorrection(CorrectionRecord):
    type: Literal["exclude"]
    photoId: str | None


class ModeCorrection(CorrectionRecord):
    type: Literal["mode"]
    fromPhotoId: str | None
    mode: Literal["flight", "train", "car"]


class SplitCorrection(CorrectionRecord):
    type: Literal["split"]
    beforePhotoId: str | None


class PhotoGroupCorrection(CorrectionRecord):
    type: Literal["transit", "merge", "home", "place"]
    photoIds: list[str]


type Correction = Annotated[
    RenameCorrection | ExcludeCorrection | ModeCorrection | SplitCorrection | PhotoGroupCorrection,
    Field(discriminator="type"),
]

correction_list = TypeAdapter(list[Correction])
