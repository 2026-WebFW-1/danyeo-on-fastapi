from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from psycopg import Connection

from app.photos.dto import PhotoDTO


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
