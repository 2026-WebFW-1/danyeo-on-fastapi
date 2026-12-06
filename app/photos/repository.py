from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from psycopg import Connection

from app.photos.dto import PhotoDTO, PhotoToSave, UploadCandidate


@dataclass(frozen=True)
class PhotoRepository:
    connection: Connection
    owner: UUID

    def lock_owner_for_photo_write(self) -> None:
        self.connection.execute(
            "select id from users where id = %s for no key update", (self.owner,)
        )

    def select_uploaded_at_for_update(self, photo_id: str) -> datetime | None:
        row = self.connection.execute(
            "select uploaded_at from photos where owner_id = %s and id = %s for update",
            (self.owner, photo_id),
        ).fetchone()
        return row["uploaded_at"] if row else None

    def delete_by_photo_id(self, photo_id: str) -> bool:
        result = self.connection.execute(
            "delete from photos where owner_id = %s and id = %s", (self.owner, photo_id)
        )
        return result.rowcount == 1

    def list_owner_photos(self) -> tuple[PhotoDTO, ...]:
        rows = self.connection.execute(
            """
            select photo.id, photo.owner_id, photo.file_name, photo.file_key,
                   photo.taken_at, photo.utc_offset,
                   photo.lat, photo.lng, photo.uploaded_at, exists (
                       select from photo_images as image
                       where (image.owner_id, image.photo_id, image.size)
                           = (photo.owner_id, photo.id, 'full')
                   ) as full, exists (
                       select from photo_images as image
                       where (image.owner_id, image.photo_id, image.size)
                           = (photo.owner_id, photo.id, 'thumb')
                   ) as thumb
            from photos as photo where photo.owner_id = %s
            order by photo.taken_at nulls last, photo.id
            """,
            (self.owner,),
        ).fetchall()
        return tuple(PhotoDTO(**row) for row in rows)

    def find_existing_photos_for_upload(
        self, photos: tuple[PhotoToSave, ...]
    ) -> list[UploadCandidate]:
        rows = self.connection.execute(
            """
            select p.id, file_name, taken_at, utc_offset, lat, lng, file_key, created_by_upload,
                   array(select size from photo_images i
                         where (i.owner_id, i.photo_id) = (p.owner_id, p.id)) as sizes
            from photos p where owner_id = %s and (id = any(%s) or file_name = any(%s))
            order by uploaded_at, id
            """,
            (self.owner, [p.id for p in photos], [p.file_name for p in photos]),
        )
        return [UploadCandidate(**row) for row in rows]

    def insert_photos_and_restore_file_keys(
        self, inserts: list[UploadCandidate], recovered: dict[str, str]
    ) -> None:
        with self.connection.cursor() as cursor:
            cursor.executemany(
                """
                insert into photos(owner_id, id, file_name, taken_at, utc_offset, lat, lng,
                                   file_key, created_by_upload)
                values (%(owner_id)s,%(id)s,%(file_name)s,%(taken_at)s,%(utc_offset)s,%(lat)s,
                        %(lng)s,%(file_key)s,%(created_by_upload)s)
                """,
                [vars(photo) | {"owner_id": self.owner} for photo in inserts],
            )
        if recovered:
            self.connection.execute(
                """
                update photos p set file_key = r.file_key
                from unnest(%s::text[], %s::text[]) as r(id, file_key)
                where p.owner_id = %s and p.id = r.id and p.file_key is null
                """,
                (list(recovered), list(recovered.values()), self.owner),
            )
