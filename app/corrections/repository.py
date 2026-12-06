from dataclasses import dataclass
from uuid import UUID

import psycopg


@dataclass(frozen=True)
class CorrectionRepository:
    connection: psycopg.Connection
    owner: UUID

    def list_owner_corrections_in_application_order(self):
        return self.connection.execute(
            """
            select c.id, c.type, c.created_at, c.name, c.mode,
                   array(
                       select cp.photo_id from correction_photos cp
                       where cp.owner_id = c.owner_id and cp.correction_id = c.id
                       order by cp.seq
                   ) as photo_ids
            from corrections c
            where c.owner_id = %s
            order by c.created_at, c.id
            """,
            (self.owner,),
        ).fetchall()
