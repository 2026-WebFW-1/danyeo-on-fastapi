from typing import Annotated, Literal, Self
from uuid import UUID

from fastapi import APIRouter, Header, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, NaiveDatetime, model_validator

from app.auth.session import SessionToken, account_session, different_origin
from app.errors import ErrorBody, ValidationErrorBody

router = APIRouter(tags=["사진"])


class PhotoInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, pattern=r"^[^/\x00]+$")
    fileName: str = Field(min_length=1, pattern=r"^[^\x00]+$")
    takenAt: NaiveDatetime | None = None
    offset: str | None = Field(default=None, pattern=r"^[+-](?:[01][0-9]|2[0-3]):[0-5][0-9]$")
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    hasImage: bool = False

    @model_validator(mode="after")
    def check_coordinates(self) -> Self:
        if (self.lat is None) != (self.lng is None):
            raise ValueError("위도와 경도를 함께 보내 주세요.")
        return self


class PhotoCollection(BaseModel):
    photos: list[PhotoInput]

    @model_validator(mode="after")
    def check_ids(self) -> Self:
        if len({photo.id for photo in self.photos}) != len(self.photos):
            raise ValueError("한 요청의 사진 ID는 서로 달라야 해요.")
        return self


class StoredPhoto(BaseModel):
    inputId: str
    status: Literal["created", "existing"]
    photoId: str
    missingSizes: list[Literal["full", "thumb"]]


class PhotoConflict(BaseModel):
    inputId: str
    status: Literal["conflict"] = "conflict"


def store_photos(conn, owner, upload_id, photos):
    # 기존 DB에는 파일명과 시각이 같은 행이 있을 수 있어 삭제하거나 유일 제약을 걸지 않는다.
    conn.execute("select id from users where id = %s for no key update", (owner,))
    candidates = conn.execute(
        """
        select p.id, file_name, taken_at, utc_offset, lat, lng, file_key, created_by_upload,
               array(select size from photo_images i
                     where (i.owner_id, i.photo_id) = (p.owner_id, p.id)) as sizes
        from photos p where owner_id = %s and (id = any(%s) or file_name = any(%s))
        order by uploaded_at, id
        """,
        (owner, [p.id for p in photos], [p.fileName for p in photos]),
    )
    by_id, by_file = {}, {}
    for row in candidates:
        by_id[row["id"]] = row
        by_file.setdefault((row["file_name"], row["taken_at"]), row)

    inserts, recovered_ids, results = [], [], []
    for photo in photos:
        key = (photo.fileName, photo.takenAt)
        values = dict(
            file_name=photo.fileName,
            taken_at=photo.takenAt,
            utc_offset=photo.offset,
            lat=photo.lat,
            lng=photo.lng,
        )
        row = by_id.get(photo.id)
        if row and any(row[k] != v for k, v in values.items()):
            results.append(PhotoConflict(inputId=photo.id))
            continue
        row = row or by_file.get(key)
        if row is None:
            row = dict(
                id=photo.id,
                owner_id=owner,
                created_by_upload=upload_id,
                sizes=[],
                file_key=f"photos:{owner}/{photo.id}" if photo.hasImage else None,
                **values,
            )
            by_id[photo.id] = by_file[key] = row
            inserts.append(row)
            created = True
        else:
            created = (
                upload_id is not None
                and row["created_by_upload"] == upload_id
                and row["id"] == photo.id
            )

        upload_key = f"photos:{owner}/{row['id']}"
        if photo.hasImage and row["file_key"] is None:
            row["file_key"] = upload_key
            recovered_ids.append(row["id"])
        can_upload = photo.hasImage and row["file_key"] == upload_key
        missing = (
            [size for size in ("full", "thumb") if size not in row["sizes"]] if can_upload else []
        )
        results.append(
            StoredPhoto(
                inputId=photo.id,
                status="created" if created else "existing",
                photoId=row["id"],
                missingSizes=missing,
            )
        )

    with conn.cursor() as cursor:
        cursor.executemany(
            """
            insert into photos(owner_id, id, file_name, taken_at, utc_offset, lat, lng,
                               file_key, created_by_upload)
            values (%(owner_id)s,%(id)s,%(file_name)s,%(taken_at)s,%(utc_offset)s,
                    %(lat)s,%(lng)s,%(file_key)s,%(created_by_upload)s)
            """,
            inserts,
        )
    if recovered_ids:
        conn.execute(
            """update photos set file_key = 'photos:' || owner_id::text || '/' || id
               where owner_id = %s and id = any(%s) and file_key is null""",
            (owner, recovered_ids),
        )
    return results


@router.post(
    "/photos",
    summary="사진 저장과 이미지 이어 올리기",
    response_model=list[StoredPhoto | PhotoConflict],
    responses={
        401: {"model": ErrorBody, "description": "세션이 없거나 만료됨"},
        403: {"model": ErrorBody, "description": "다른 출처의 브라우저 요청"},
        409: {"model": ErrorBody, "description": "요청을 시작한 계정이 바뀜"},
        422: {"model": ValidationErrorBody, "description": "입력값 오류"},
        500: {"model": ErrorBody, "description": "서버 처리 실패"},
        503: {"model": ErrorBody, "description": "DB 연결 또는 쓰기 불가"},
    },
)
def create_photos(
    payload: PhotoCollection,
    request: Request,
    response: Response,
    token: SessionToken,
    expected_user_id: Annotated[UUID | None, Header(alias="X-User-Id")] = None,
    upload_id: Annotated[UUID | None, Header(alias="X-Upload-Id")] = None,
):
    if different_origin(request):
        return JSONResponse(
            {"code": "ORIGIN_MISMATCH", "message": "이 주소에서는 사진을 저장할 수 없어요."},
            status_code=403,
        )
    with account_session(token, expected_user_id) as session:
        if isinstance(session, JSONResponse):
            return session
        conn, owner = session
        results = store_photos(conn, owner, upload_id, payload.photos)
    response.headers["Cache-Control"] = "no-store"
    return results
