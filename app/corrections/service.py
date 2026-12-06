from app.corrections.models import (
    Correction,
    ExcludeCorrection,
    ModeCorrection,
    PhotoGroupCorrection,
    RenameCorrection,
    SplitCorrection,
)
from app.corrections.repository import CorrectionRepository


def correction_from_row(row) -> Correction:
    fields = {"id": row["id"], "createdAt": row["created_at"], "type": row["type"]}
    photo_ids = row["photo_ids"]
    target = photo_ids[0] if photo_ids else None
    match row["type"]:
        case "rename":
            return RenameCorrection(**fields, name=row["name"], anchorPhotoId=target)
        case "exclude":
            return ExcludeCorrection(**fields, photoId=target)
        case "mode":
            return ModeCorrection(**fields, mode=row["mode"], fromPhotoId=target)
        case "split":
            return SplitCorrection(**fields, beforePhotoId=target)
        case _:
            return PhotoGroupCorrection(**fields, photoIds=photo_ids)


def list_corrections(repository: CorrectionRepository) -> list[Correction]:
    return [
        correction_from_row(row) for row in repository.list_owner_corrections_in_application_order()
    ]


def delete_correction(repository: CorrectionRepository, correction_id: str) -> None:
    repository.lock_owner_for_correction_write()
    repository.delete_by_correction_id(correction_id)
