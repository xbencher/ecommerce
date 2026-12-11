"""S3-compatible object storage (Cloudflare R2 in production).

boto3 is synchronous; calls run in a worker thread so the event loop never blocks.
"""

from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Final, Protocol

import anyio
import boto3
from botocore.config import Config

from commerce_api.settings import Settings

if TYPE_CHECKING:
    # boto3-stubs is a dev dependency: types only, never imported at runtime.
    from mypy_boto3_s3.client import S3Client

# Uploaded catalog media never changes under a key (new upload = new key), so it can be
# cached by browsers and the CDN forever.
IMMUTABLE_CACHE: Final = "public, max-age=31536000, immutable"


class ObjectStorage(Protocol):
    async def put(self, key: str, body: bytes, content_type: str) -> None: ...

    async def delete(self, key: str) -> None: ...

    def public_url(self, key: str) -> str: ...


@dataclass(frozen=True, slots=True)
class S3Storage:
    client: "S3Client"
    bucket: str
    base_url: str

    async def put(self, key: str, body: bytes, content_type: str) -> None:
        await anyio.to_thread.run_sync(
            partial(
                self.client.put_object,
                Bucket=self.bucket,
                Key=key,
                Body=body,
                ContentType=content_type,
                CacheControl=IMMUTABLE_CACHE,
                ContentDisposition="inline",
            )
        )

    async def delete(self, key: str) -> None:
        await anyio.to_thread.run_sync(
            partial(self.client.delete_object, Bucket=self.bucket, Key=key)
        )

    def public_url(self, key: str) -> str:
        return f"{self.base_url}/{key}"


def _client(settings: Settings, endpoint: str) -> "S3Client":
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name=settings.S3_REGION,
        aws_access_key_id=settings.S3_ACCESS_KEY_ID.get_secret_value(),
        aws_secret_access_key=settings.S3_SECRET_ACCESS_KEY.get_secret_value(),
        config=Config(
            signature_version="s3v4",
            connect_timeout=3,
            read_timeout=30,
            retries={"max_attempts": 3, "mode": "standard"},
            # R2 and most S3-compatible servers want path-style addressing.
            s3={"addressing_style": "path"},
        ),
    )


def s3_storage(settings: Settings) -> S3Storage:
    client = _client(settings, str(settings.S3_ENDPOINT_URL).rstrip("/"))
    return S3Storage(client=client, bucket=settings.MEDIA_BUCKET, base_url=settings.media_base_url)


# Customer uploads are private: never cached by shared caches, never publicly readable.
PRIVATE_CACHE: Final = "private, max-age=600"


class PrivateStorage(Protocol):
    """The private uploads bucket. Objects are only ever read through signed URLs."""

    async def put(self, key: str, body: bytes, content_type: str) -> None: ...

    async def delete(self, key: str) -> None: ...

    def signed_url(self, key: str) -> str: ...


@dataclass(frozen=True, slots=True)
class S3PrivateStorage:
    client: "S3Client"
    # A client for the host browsers reach; presigning is local computation, no network.
    presigner: "S3Client"
    bucket: str
    ttl_seconds: int

    async def put(self, key: str, body: bytes, content_type: str) -> None:
        await anyio.to_thread.run_sync(
            partial(
                self.client.put_object,
                Bucket=self.bucket,
                Key=key,
                Body=body,
                ContentType=content_type,
                CacheControl=PRIVATE_CACHE,
                ContentDisposition="inline",
            )
        )

    async def delete(self, key: str) -> None:
        await anyio.to_thread.run_sync(
            partial(self.client.delete_object, Bucket=self.bucket, Key=key)
        )

    def signed_url(self, key: str) -> str:
        return self.presigner.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": key},
            ExpiresIn=self.ttl_seconds,
        )


def s3_private_storage(settings: Settings) -> S3PrivateStorage:
    return S3PrivateStorage(
        client=_client(settings, str(settings.S3_ENDPOINT_URL).rstrip("/")),
        presigner=_client(settings, settings.presign_endpoint),
        bucket=settings.UPLOADS_BUCKET,
        ttl_seconds=settings.UPLOAD_URL_TTL_SECONDS,
    )
