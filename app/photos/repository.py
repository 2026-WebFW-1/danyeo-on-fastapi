from dataclasses import dataclass
from uuid import UUID

from psycopg import Connection

from app.photos.dto import PhotoDTO, PhotoToSave, RegisteredPhotoFile, UploadCandidate


@dataclass(frozen=True)
class PhotoRepository:
    connection: Connection
    owner: UUID

    def find_image_object_key(self, photo_id: str, size: str) -> str | None:
        image = self.connection.execute(
            """select coalesce(object_key, owner_id || '/' || size || '/' || photo_id || '.webp')
                      as object_key from photo_images
               where owner_id = %s and photo_id = %s and size = %s""",
            (self.owner, photo_id, size),
        ).fetchone()
        return image["object_key"] if image else None

    def register_image_object(self, photo_id: str, size: str, object_key: str) -> None:
        self.connection.execute(
            """insert into photo_images(owner_id, photo_id, size, object_key)
               values (%s,%s,%s,%s) on conflict (owner_id, photo_id, size)
               do update set object_key = excluded.object_key""",
            (self.owner, photo_id, size, object_key),
        )

    def lock_owner_for_photo_write(self) -> None:
        self.connection.execute(
            "select id from users where id = %s for no key update", (self.owner,)
        )

    def select_uploaded_at_and_file_key_for_update(
        self, photo_id: str
    ) -> RegisteredPhotoFile | None:
        photo = self.connection.execute(
            "select uploaded_at, file_key from photos where owner_id = %s and id = %s for update",
            (self.owner, photo_id),
        ).fetchone()
        return RegisteredPhotoFile(**photo) if photo else None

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

    def find_candidates_by_id_or_file_name(
        self, photos: tuple[PhotoToSave, ...]
    ) -> list[UploadCandidate]:
        rows = self.connection.execute(
            """
            select photo.id, file_name, taken_at, utc_offset, lat, lng, file_key, created_by_upload,
                   uploaded_at,
                   array(select size from photo_images as image
                         where (image.owner_id, image.photo_id) = (photo.owner_id, photo.id)
                   ) as sizes
            from photos as photo where owner_id = %s and (id = any(%s) or file_name = any(%s))
            order by uploaded_at, id
            """,
            (self.owner, [photo.id for photo in photos], [photo.file_name for photo in photos]),
        )
        return [UploadCandidate(**row) for row in rows]

    def insert_photos_and_fill_missing_file_keys(
        self, new_photos: list[UploadCandidate], file_keys_to_fill: dict[str, str]
    ) -> None:
        with self.connection.cursor() as cursor:
            cursor.executemany(
                """
                insert into photos(owner_id, id, file_name, taken_at, utc_offset, lat, lng,
                                   file_key, created_by_upload, uploaded_at)
                values (%(owner_id)s,%(id)s,%(file_name)s,%(taken_at)s,%(utc_offset)s,%(lat)s,
                        %(lng)s,%(file_key)s,%(created_by_upload)s,%(uploaded_at)s)
                """,
                [vars(photo) | {"owner_id": self.owner} for photo in new_photos],
            )
        if file_keys_to_fill:
            self.connection.execute(
                """
                update photos as photo set file_key = missing_key.file_key
                from unnest(%s::text[], %s::text[]) as missing_key(id, file_key)
                where photo.owner_id = %s and photo.id = missing_key.id
                  and photo.file_key is null
                """,
                (list(file_keys_to_fill), list(file_keys_to_fill.values()), self.owner),
            )
