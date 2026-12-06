from app.corrections.models import (
    Correction,
    ExcludeCorrection,
    ModeCorrection,
    PhotoGroupCorrection,
    RenameCorrection,
    SplitCorrection,
)
from app.corrections.repository import CorrectionRepository


def list_corrections(repository: CorrectionRepository) -> list[Correction]:
    corrections = []
    for row in repository.list_owner_corrections_in_application_order():
        fields = {"id": row["id"], "createdAt": row["created_at"], "type": row["type"]}
        photo_ids = row["photo_ids"]
        target = photo_ids[0] if photo_ids else None
        match row["type"]:
            case "rename":
                correction = RenameCorrection(**fields, name=row["name"], anchorPhotoId=target)
            case "exclude":
                correction = ExcludeCorrection(**fields, photoId=target)
            case "mode":
                correction = ModeCorrection(**fields, mode=row["mode"], fromPhotoId=target)
            case "split":
                correction = SplitCorrection(**fields, beforePhotoId=target)
            case _:
                correction = PhotoGroupCorrection(**fields, photoIds=photo_ids)
        corrections.append(correction)
    return corrections
