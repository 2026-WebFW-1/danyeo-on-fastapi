import hashlib
from contextlib import closing
from functools import lru_cache
from uuid import UUID

import boto3.session
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.config import settings


class PhotoStorageUnavailable(Exception):
    pass


@lru_cache(maxsize=1)
def photo_bucket_client(endpoint: str):
    return boto3.session.Session().client(
        "s3",
        endpoint_url=endpoint,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            connect_timeout=3,
            read_timeout=5,
            retries={"total_max_attempts": 1},
        ),
    )


def read_image_object(image_object_key: str) -> bytes | None:
    if not settings.photo_s3_endpoint:
        raise PhotoStorageUnavailable
    try:
        client = photo_bucket_client(settings.photo_s3_endpoint)
        stored_object = client.get_object(Bucket="photos", Key=image_object_key)
        with closing(stored_object["Body"]) as stream:
            return stream.read()
    except ClientError as error:
        if error.response["Error"]["Code"] == "NoSuchKey":
            return None
        raise PhotoStorageUnavailable from error
    except BotoCoreError as error:
        raise PhotoStorageUnavailable from error


def image_media_type(content: bytes) -> str:
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        return "image/webp"
    raise ValueError("저장한 이미지의 형식을 확인할 수 없습니다.")


def write_image_by_content_hash(owner: UUID, content: bytes, media_type: str) -> str:
    if not settings.photo_s3_endpoint:
        raise PhotoStorageUnavailable
    object_key = f"{owner}/content/{hashlib.sha256(content).hexdigest()}"
    try:
        photo_bucket_client(settings.photo_s3_endpoint).put_object(
            Bucket="photos", Key=object_key, Body=content, ContentType=media_type
        )
    except (BotoCoreError, ClientError) as error:
        raise PhotoStorageUnavailable from error
    return object_key
