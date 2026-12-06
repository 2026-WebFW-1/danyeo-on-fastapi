from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from fastapi.responses import JSONResponse

from app.auth.session import account_session
from app.photos.repository import PhotoRepository
from app.photos.service import PhotoService


@contextmanager
def open_photo_service_for_session(
    token: str | None, expected_user_id: UUID | None
) -> Iterator[PhotoService | JSONResponse]:
    with account_session(token, expected_user_id) as session:
        if isinstance(session, JSONResponse):
            yield session
            return
        connection, owner = session
        yield PhotoService(PhotoRepository(connection, owner))
