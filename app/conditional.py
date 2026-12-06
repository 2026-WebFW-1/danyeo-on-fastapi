import hashlib
from uuid import UUID

from fastapi import Response


def conditional_list_response(owner: UUID, body: bytes, if_none_match: str | None) -> Response:
    etag = '"' + hashlib.sha256(owner.bytes + body).hexdigest() + '"'
    headers = {"ETag": etag, "Cache-Control": "private, no-cache", "Vary": "Cookie, X-User-Id"}
    tags = [tag.strip() for tag in (if_none_match or "").split(",")]
    if "*" in tags or any(tag.removeprefix("W/") == etag for tag in tags):
        return Response(status_code=304, headers=headers)
    return Response(body, media_type="application/json", headers=headers)
