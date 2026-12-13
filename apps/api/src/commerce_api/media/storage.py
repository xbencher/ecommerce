"""S3-compatible object storage (Cloudflare R2 in production).

boto3 is synchronous; calls run in a worker thread so the event loop never blocks.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime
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


@dataclass(frozen=True, slots=True)
class S3Access:
    """Credentials and region for the S3-compatible store, shared by the API and the worker."""

    region: str
    access_key_id: str
    secret_access_key: str


def s3_access(settings: Settings) -> S3Access:
    return S3Access(
        region=settings.S3_REGION,
        access_key_id=settings.S3_ACCESS_KEY_ID.get_secret_value(),
        secret_access_key=settings.S3_SECRET_ACCESS_KEY.get_secret_value(),
    )


def s3_client(access: S3Access, endpoint: str) -> "S3Client":
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name=access.region,
        aws_access_key_id=access.access_key_id,
        aws_secret_access_key=access.secret_access_key,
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
    client = s3_client(s3_access(settings), str(settings.S3_ENDPOINT_URL).rstrip("/"))
    return S3Storage(client=client, bucket=settings.MEDIA_BUCKET, base_url=settings.media_base_url)


# Customer uploads are private: never cached by shared caches, never publicly readable.
PRIVATE_CACHE: Final = "private, max-age=600"


class PrivateStorage(Protocol):
    """The private uploads bucket. Objects are only ever read through signed URLs."""

    async def put(self, key: str, body: bytes, content_type: str) -> None: ...

    async def delete(self, key: str) -> None: ...

    def signed_url(self, key: str) -> str: ...

    def signed_download_url(self, key: str, filename: str) -> str: ...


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

    def signed_download_url(self, key: str, filename: str) -> str:
        """As `signed_url`, but the browser saves the file instead of showing it."""
        safe = "".join(c for c in filename if c.isalnum() or c in "._-") or "download"
        return self.presigner.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": self.bucket,
                "Key": key,
                "ResponseContentDisposition": f'attachment; filename="{safe}"',
            },
            ExpiresIn=self.ttl_seconds,
        )


@dataclass(frozen=True, slots=True)
class S3Bucket:
    """Plain read/write access to one bucket, for background jobs (proofs, print files)."""

    client: "S3Client"
    bucket: str

    async def get(self, key: str, max_bytes: int) -> bytes:
        """The object's bytes; refuses objects larger than `max_bytes`."""
        head = await anyio.to_thread.run_sync(
            partial(self.client.head_object, Bucket=self.bucket, Key=key)
        )
        if head["ContentLength"] > max_bytes:
            msg = f"object {key!r} is larger than {max_bytes} bytes"
            raise ValueError(msg)
        response = await anyio.to_thread.run_sync(
            partial(self.client.get_object, Bucket=self.bucket, Key=key)
        )
        body = response["Body"]
        try:
            return await anyio.to_thread.run_sync(partial(body.read, max_bytes + 1))
        finally:
            body.close()

    async def put(self, key: str, body: bytes, content_type: str) -> None:
        await self._put(key, body, content_type, PRIVATE_CACHE)

    async def put_public(self, key: str, body: bytes, content_type: str) -> None:
        """For the public catalog bucket: the key never changes content, so cache forever."""
        await self._put(key, body, content_type, IMMUTABLE_CACHE)

    async def _put(self, key: str, body: bytes, content_type: str, cache: str) -> None:
        await anyio.to_thread.run_sync(
            partial(
                self.client.put_object,
                Bucket=self.bucket,
                Key=key,
                Body=body,
                ContentType=content_type,
                CacheControl=cache,
            )
        )

    async def delete(self, key: str) -> None:
        await anyio.to_thread.run_sync(
            partial(self.client.delete_object, Bucket=self.bucket, Key=key)
        )

    async def pages(self, prefix: str, before: datetime) -> AsyncIterator[list[str]]:
        """Keys under `prefix` last written before `before`, one listing page at a time."""
        token: str | None = None
        while True:
            listing = partial(self.client.list_objects_v2, Bucket=self.bucket, Prefix=prefix)
            if token is not None:
                listing = partial(listing, ContinuationToken=token)
            page = await anyio.to_thread.run_sync(listing)
            yield [
                item["Key"]
                for item in page.get("Contents", [])
                if "Key" in item and "LastModified" in item and item["LastModified"] < before
            ]
            token = page.get("NextContinuationToken")
            if not page.get("IsTruncated") or token is None:
                return


def s3_private_storage(settings: Settings) -> S3PrivateStorage:
    return S3PrivateStorage(
        client=s3_client(s3_access(settings), str(settings.S3_ENDPOINT_URL).rstrip("/")),
        presigner=s3_client(s3_access(settings), settings.presign_endpoint),
        bucket=settings.UPLOADS_BUCKET,
        ttl_seconds=settings.UPLOAD_URL_TTL_SECONDS,
    )
