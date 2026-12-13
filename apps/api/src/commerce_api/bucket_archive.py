"""Back up and restore the two object buckets as one tar stream (ADR 0021).

    docker compose exec -T api python -m commerce_api.bucket_archive export > buckets.tar
    docker compose exec -T api python -m commerce_api.bucket_archive import < buckets.tar

The archive holds every object of the catalog-media bucket under `media/` and of the
customer-uploads bucket under `uploads/`, each with its content type and cache policy, so a
restore serves exactly what was backed up. It works against any S3-compatible store (SeaweedFS
here, R2 in production) because it goes through the same client as the application.

Customer uploads are personal data: the archive must be encrypted at rest wherever it is kept
(see docs/runbooks/backup-restore.md). Objects are streamed one at a time, so memory stays
bounded by the largest object, which the application already caps.
"""

import argparse
import io
import sys
import tarfile
from collections.abc import Buffer, Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import PurePosixPath
from typing import IO, TYPE_CHECKING, Final, Protocol, override

from commerce_api.media.storage import s3_access, s3_client
from commerce_api.settings import Settings, get_settings

if TYPE_CHECKING:
    from mypy_boto3_s3.client import S3Client

# Larger than any object the application writes (uploads, print files and proofs are capped
# well below this); an object or archive member above it is refused rather than buffered.
MAX_OBJECT_BYTES: Final = 256 * 1024 * 1024
CONTENT_TYPE: Final = "COMMERCE.content_type"
CACHE_CONTROL: Final = "COMMERCE.cache_control"
DEFAULT_TYPE: Final = "application/octet-stream"


class ArchiveError(Exception):
    """The archive, or an object in a bucket, is not one this command can carry safely."""


@dataclass(frozen=True, slots=True)
class Bucket:
    alias: str
    name: str


class Readable(Protocol):
    def read(self, amt: int | None = None, /) -> bytes: ...

    def close(self) -> None: ...


class _Stream(io.RawIOBase):
    """A readable object (S3's streaming body) as the binary stream tarfile copies from."""

    def __init__(self, source: Readable) -> None:
        super().__init__()
        self._source = source

    @override
    def readable(self) -> bool:
        return True

    @override
    def readinto(self, buffer: Buffer, /) -> int:
        view = memoryview(buffer).cast("B")
        chunk = self._source.read(len(view))
        view[: len(chunk)] = chunk
        return len(chunk)


@dataclass(frozen=True, slots=True)
class StoredObject:
    size: int
    modified: datetime
    content_type: str
    cache_control: str
    body: Readable


class Store(Protocol):
    """The three bucket operations a backup needs."""

    def keys(self, bucket: str) -> Iterator[str]: ...

    def open(self, bucket: str, key: str) -> StoredObject: ...

    def put(self, bucket: str, key: str, body: bytes, content_type: str, cache: str) -> None: ...


@dataclass(frozen=True, slots=True)
class S3Store:
    client: "S3Client"

    def keys(self, bucket: str) -> Iterator[str]:
        token: str | None = None
        while True:
            page = (
                self.client.list_objects_v2(Bucket=bucket, ContinuationToken=token)
                if token is not None
                else self.client.list_objects_v2(Bucket=bucket)
            )
            for item in page.get("Contents", []):
                key = item.get("Key")
                if key is not None:
                    yield key
            token = page.get("NextContinuationToken")
            if not page.get("IsTruncated") or token is None:
                return

    def open(self, bucket: str, key: str) -> StoredObject:
        response = self.client.get_object(Bucket=bucket, Key=key)
        return StoredObject(
            size=response["ContentLength"],
            modified=response["LastModified"],
            content_type=response.get("ContentType", DEFAULT_TYPE),
            cache_control=response.get("CacheControl", ""),
            body=response["Body"],
        )

    def put(self, bucket: str, key: str, body: bytes, content_type: str, cache: str) -> None:
        if cache:
            self.client.put_object(
                Bucket=bucket, Key=key, Body=body, ContentType=content_type, CacheControl=cache
            )
        else:
            self.client.put_object(Bucket=bucket, Key=key, Body=body, ContentType=content_type)


def buckets(settings: Settings) -> tuple[Bucket, Bucket]:
    return Bucket("media", settings.MEDIA_BUCKET), Bucket("uploads", settings.UPLOADS_BUCKET)


def safe_key(key: str) -> str:
    """The key, if it is a plain relative path; archive names come from outside on import."""
    parts = PurePosixPath(key).parts
    if not key or key.startswith("/") or "\x00" in key or ".." in parts or key != "/".join(parts):
        msg = f"unsafe object key {key!r}"
        raise ArchiveError(msg)
    return key


def export_archive(store: Store, targets: Sequence[Bucket], out: IO[bytes]) -> dict[str, int]:
    """Write every object of `targets` to `out` as a tar stream; returns objects per bucket."""
    counts = {target.alias: 0 for target in targets}
    with tarfile.open(fileobj=out, mode="w|", format=tarfile.PAX_FORMAT) as archive:
        for target in targets:
            for key in store.keys(target.name):
                found = store.open(target.name, safe_key(key))
                try:
                    if found.size > MAX_OBJECT_BYTES:
                        msg = f"{target.alias}/{key} is {found.size} bytes, above the limit"
                        raise ArchiveError(msg)
                    member = tarfile.TarInfo(f"{target.alias}/{key}")
                    member.size = found.size
                    member.mode = 0o600
                    member.mtime = int(found.modified.timestamp())
                    member.pax_headers = {
                        CONTENT_TYPE: found.content_type,
                        CACHE_CONTROL: found.cache_control,
                    }
                    archive.addfile(member, io.BufferedReader(_Stream(found.body)))
                finally:
                    found.body.close()
                counts[target.alias] += 1
    return counts


def import_archive(store: Store, targets: Sequence[Bucket], source: IO[bytes]) -> dict[str, int]:
    """Put every object in the tar stream back into its bucket; returns objects per bucket."""
    by_alias = {target.alias: target for target in targets}
    counts = {target.alias: 0 for target in targets}
    with tarfile.open(fileobj=source, mode="r|") as archive:
        for member in archive:
            alias, _, key = member.name.partition("/")
            target = by_alias.get(alias)
            if target is None or not member.isfile():
                msg = f"unexpected archive member {member.name!r}"
                raise ArchiveError(msg)
            if member.size > MAX_OBJECT_BYTES:
                msg = f"{member.name} is {member.size} bytes, above the limit"
                raise ArchiveError(msg)
            data = archive.extractfile(member)
            if data is None:
                msg = f"unreadable archive member {member.name!r}"
                raise ArchiveError(msg)
            store.put(
                target.name,
                safe_key(key),
                data.read(),
                member.pax_headers.get(CONTENT_TYPE, DEFAULT_TYPE),
                member.pax_headers.get(CACHE_CONTROL, ""),
            )
            counts[alias] += 1
    return counts


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="commerce_api.bucket_archive", description=__doc__)
    parser.add_argument("action", choices=["export", "import"])
    action: str = parser.parse_args(argv).action
    settings = get_settings()
    store = S3Store(s3_client(s3_access(settings), str(settings.S3_ENDPOINT_URL).rstrip("/")))
    targets = buckets(settings)
    try:
        if action == "export":
            counts = export_archive(store, targets, sys.stdout.buffer)
        else:
            counts = import_archive(store, targets, sys.stdin.buffer)
    except (ArchiveError, tarfile.TarError) as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 1
    summary = ", ".join(f"{alias} {count}" for alias, count in counts.items())
    sys.stderr.write(f"{action}: {summary} objects\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
