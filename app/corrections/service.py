from app.corrections.inputs import AnchorMoveInput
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


class AnchorMoveRejected(Exception):
    pass


def move_correction_anchor(
    repository: CorrectionRepository, correction_id: str, move: AnchorMoveInput
) -> None:
    correction_type = repository.select_type_for_no_key_update(correction_id)
    if correction_type is None:
        raise AnchorMoveRejected("CORRECTION_NOT_FOUND")
    if repository.count_owned_photos_for_key_share([move.to_photo_id]) == 0:
        raise AnchorMoveRejected("PHOTO_NOT_FOUND")
    if correction_type not in ("split", "merge") or move.to_photo_id in move.expected_photo_ids:
        raise AnchorMoveRejected("CORRECTION_ANCHOR_CONFLICT")

    current_photo_ids = repository.select_ordered_photo_ids_for_update(correction_id)
    moved_photo_ids = [
        move.to_photo_id if photo_id == move.from_photo_id else photo_id
        for photo_id in move.expected_photo_ids
    ]
    if current_photo_ids == moved_photo_ids:
        return
    if current_photo_ids != move.expected_photo_ids:
        raise AnchorMoveRejected("CORRECTION_ANCHOR_CONFLICT")
    if not repository.replace_linked_photo(correction_id, move.from_photo_id, move.to_photo_id):
        raise AnchorMoveRejected("CORRECTION_ANCHOR_CONFLICT")
