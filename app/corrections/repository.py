from dataclasses import dataclass
from uuid import UUID

import psycopg

TARGET_PHOTOS = """
    array(select cp.photo_id from correction_photos cp
          where cp.owner_id = c.owner_id and cp.correction_id = c.id order by cp.seq)
"""


@dataclass(frozen=True)
class CorrectionRepository:
    connection: psycopg.Connection
    owner: UUID

    def list_owner_corrections_in_application_order(self):
        return self.connection.execute(
            f"""
            select c.id, c.type, c.created_at, c.name, c.mode,
                   {TARGET_PHOTOS} as photo_ids
            from corrections c
            where c.owner_id = %s
            order by c.created_at, c.id
            """,
            (self.owner,),
        ).fetchall()

    def lock_owner_for_correction_write(self):
        self.connection.execute(
            "select id from users where id = %s for no key update", (self.owner,)
        )

    def delete_by_correction_id(self, correction_id: str) -> None:
        self.connection.execute(
            "delete from corrections where owner_id = %s and id = %s", (self.owner, correction_id)
        )

    def select_by_request_id_for_key_share(self, request_id):
        return self.connection.execute(
            f"""
            select saved.*, r.original_photo_ids from (values (%s::uuid, %s::text)) req(owner, id)
            left join correction_save_requests r on (r.owner_id, r.request_id) = (req.owner, req.id)
            left join lateral (
                select c.id, c.type, c.created_at, c.name, c.mode, {TARGET_PHOTOS} as photo_ids
                from corrections c where c.owner_id = req.owner
                and c.id = case when r.request_id is null then req.id else r.correction_id end
                for key share of c
            ) saved on true
            """,
            (self.owner, request_id),
        ).fetchone()

    def count_owned_photos_for_key_share(self, photo_ids):
        return self.connection.execute(
            "select id from photos where owner_id = %s and id = any(%s) order by id for key share",
            (self.owner, photo_ids),
        ).rowcount

    def select_exclusion_for_key_share(self, photo_id):
        return self.connection.execute(
            """select c.id, c.created_at from corrections c join correction_photos cp
               on (cp.owner_id, cp.correction_id) = (c.owner_id, c.id)
               where c.owner_id = %s and cp.photo_id = %s and c.type = 'exclude'
               order by c.created_at, c.id limit 1 for key share of c""",
            (self.owner, photo_id),
        ).fetchone()

    def insert_with_photo_links(self, correction_id, fields, photo_ids):
        saved = self.connection.execute(
            """insert into corrections (owner_id, id, type, name, mode, created_at)
               values (%s, %s, %s, %s, %s, clock_timestamp()) returning id, created_at""",
            (self.owner, correction_id, fields["type"], fields.get("name"), fields.get("mode")),
        ).fetchone()
        self.connection.execute(
            """insert into correction_photos (owner_id, correction_id, seq, photo_id)
               select %s, %s, position - 1, photo_id
               from unnest(%s::text[]) with ordinality as targets(photo_id, position)""",
            (self.owner, correction_id, photo_ids),
        )
        return saved

    def record_request_targets(self, request_id, correction_id, photo_ids):
        self.connection.execute(
            """insert into correction_save_requests
               (owner_id, request_id, correction_id, original_photo_ids) values (%s, %s, %s, %s)""",
            (self.owner, request_id, correction_id, photo_ids),
        )

    def select_type_for_no_key_update(self, correction_id: str) -> str | None:
        row = self.connection.execute(
            "select type from corrections where owner_id=%s and id=%s for no key update",
            (self.owner, correction_id),
        ).fetchone()
        return row["type"] if row else None

    def select_ordered_photo_ids_for_update(self, correction_id: str) -> list[str]:
        rows = self.connection.execute(
            "select photo_id from correction_photos where owner_id=%s and correction_id=%s "
            "order by seq for update",
            (self.owner, correction_id),
        ).fetchall()
        return [row["photo_id"] for row in rows]

    def replace_linked_photo(
        self, correction_id: str, from_photo_id: str, to_photo_id: str
    ) -> bool:
        result = self.connection.execute(
            "update correction_photos set photo_id=%s "
            "where owner_id=%s and correction_id=%s and photo_id=%s",
            (to_photo_id, self.owner, correction_id, from_photo_id),
        )
        return result.rowcount == 1
