from app.corrections.inputs import CorrectionInput
from app.corrections.models import Correction
from app.corrections.repository import CorrectionRepository
from app.corrections.service import correction_from_row


class CorrectionSaveRejected(Exception):
    pass


def save_correction(
    repository: CorrectionRepository, request_id: str, payload: CorrectionInput
) -> tuple[Correction, bool]:
    fields = payload.model_dump(by_alias=True)
    photo_ids = payload.target_photo_ids
    repository.lock_owner_for_correction_write()
    previous = repository.select_by_request_id_for_key_share(request_id)
    original = previous["original_photo_ids"]
    if previous["id"] is not None:
        saved_ids = previous["photo_ids"] if original is None else original
        if (previous["type"], previous["name"], previous["mode"], saved_ids) != (
            payload.type,
            fields.get("name"),
            fields.get("mode"),
            photo_ids,
        ):
            raise CorrectionSaveRejected("CORRECTION_ID_CONFLICT")
        if original is None:
            repository.record_request_targets(request_id, previous["id"], photo_ids)
        return correction_from_row(previous), False

    if original is not None:
        raise CorrectionSaveRejected("CORRECTION_REMOVED")
    if repository.count_owned_photos_for_key_share(photo_ids) != len(photo_ids):
        raise CorrectionSaveRejected("PHOTO_NOT_FOUND")
    existing = (
        repository.select_exclusion_for_key_share(payload.photo_id)
        if payload.type == "exclude"
        else None
    )
    saved = existing or repository.insert_with_photo_links(request_id, fields, photo_ids)
    repository.record_request_targets(request_id, saved["id"], photo_ids)
    return correction_from_row({**fields, **saved, "photo_ids": photo_ids}), existing is None
