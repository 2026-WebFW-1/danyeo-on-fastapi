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
            select p.id, p.owner_id, p.file_name, p.file_key, p.taken_at, p.utc_offset,
                   p.lat, p.lng, p.uploaded_at, exists (
                       select from photo_images i where (i.owner_id, i.photo_id, i.size)
                           = (p.owner_id, p.id, 'full')
                   ) as full, exists (
                       select from photo_images i where (i.owner_id, i.photo_id, i.size)
                           = (p.owner_id, p.id, 'thumb')
                   ) as thumb
            from photos p where p.owner_id = %s order by p.taken_at nulls last, p.id
            """,
            (self.owner,),
        ).fetchall()
        return tuple(PhotoDTO(**row) for row in rows)
