"""The bucket backup archive (ADR 0021): a round trip keeps every object, its type and cache
policy, and an archive that tries to write outside the two buckets is refused."""

import io
import tarfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime

import pytest

from commerce_api.bucket_archive import (
    CACHE_CONTROL,
    CONTENT_TYPE,
    MAX_OBJECT_BYTES,
    ArchiveError,
    Bucket,
    StoredObject,
    export_archive,
    import_archive,
    main,
    safe_key,
)
from commerce_api.media.storage import IMMUTABLE_CACHE
from tests.conftest import make_settings

TARGETS = (Bucket("media", "catalog-media"), Bucket("uploads", "customer-uploads"))
WHEN = datetime(2026, 12, 1, 9, 30, tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class Kept:
    body: bytes
    content_type: str
    cache: str


@dataclass(slots=True)
class MemoryStore:
    objects: dict[tuple[str, str], Kept] = field(default_factory=dict)
    # Pretend size for one key, to try the limit without allocating it.
    claimed: dict[str, int] = field(default_factory=dict)

    def keys(self, bucket: str) -> Iterator[str]:
        yield from sorted(key for name, key in self.objects if name == bucket)

    def open(self, bucket: str, key: str) -> StoredObject:
        kept = self.objects[bucket, key]
        return StoredObject(
            size=self.claimed.get(key, len(kept.body)),
            modified=WHEN,
            content_type=kept.content_type,
            cache_control=kept.cache,
            body=io.BytesIO(kept.body),
        )

    def put(self, bucket: str, key: str, body: bytes, content_type: str, cache: str) -> None:
        self.objects[bucket, key] = Kept(body, content_type, cache)


def archive_of(members: dict[str, bytes]) -> io.BytesIO:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w", format=tarfile.PAX_FORMAT) as archive:
        for name, body in members.items():
            member = tarfile.TarInfo(name)
            member.size = len(body)
            member.pax_headers = {CONTENT_TYPE: "image/webp", CACHE_CONTROL: ""}
            archive.addfile(member, io.BytesIO(body))
    out.seek(0)
    return out


def test_a_round_trip_restores_every_object_as_it_was() -> None:
    source = MemoryStore()
    source.put(
        "catalog-media", "products/p1/a.webp", b"\x00webp" * 4000, "image/webp", IMMUTABLE_CACHE
    )
    source.put("catalog-media", "products/p1/a.card.jpg", b"jpeg", "image/jpeg", IMMUTABLE_CACHE)
    source.put("customer-uploads", "uploads/u1/photo.png", b"png", "image/png", "")
    source.put("customer-uploads", "proofs/r1/proof.pdf", b"%PDF", "application/pdf", "private")
    archive = io.BytesIO()
    assert export_archive(source, TARGETS, archive) == {"media": 2, "uploads": 2}

    archive.seek(0)
    restored = MemoryStore()
    assert import_archive(restored, TARGETS, archive) == {"media": 2, "uploads": 2}
    assert restored.objects == source.objects


def test_an_empty_store_makes_an_empty_archive_that_restores_nothing() -> None:
    archive = io.BytesIO()
    assert export_archive(MemoryStore(), TARGETS, archive) == {"media": 0, "uploads": 0}
    archive.seek(0)
    restored = MemoryStore()
    assert import_archive(restored, TARGETS, archive) == {"media": 0, "uploads": 0}
    assert restored.objects == {}


@pytest.mark.parametrize(
    "name",
    [
        "media/../uploads/x",
        "media//etc/passwd",
        "elsewhere/x.webp",
        "media/",
        "media/a/./b",
    ],
)
def test_members_outside_the_two_buckets_are_refused(name: str) -> None:
    restored = MemoryStore()
    with pytest.raises(ArchiveError):
        import_archive(restored, TARGETS, archive_of({name: b"x"}))
    assert restored.objects == {}


def test_links_and_folders_are_refused() -> None:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as archive:
        link = tarfile.TarInfo("media/link")
        link.type = tarfile.SYMTYPE
        link.linkname = "/etc/passwd"
        archive.addfile(link)
    out.seek(0)
    with pytest.raises(ArchiveError):
        import_archive(MemoryStore(), TARGETS, out)


def test_an_object_above_the_limit_is_not_archived() -> None:
    source = MemoryStore()
    source.put("catalog-media", "huge.webp", b"x", "image/webp", "")
    source.claimed["huge.webp"] = MAX_OBJECT_BYTES + 1
    with pytest.raises(ArchiveError):
        export_archive(source, TARGETS, io.BytesIO())


@pytest.mark.parametrize("key", ["a.webp", "products/p1/a.webp", "uploads/u/1.png"])
def test_plain_keys_are_safe(key: str) -> None:
    assert safe_key(key) == key


def test_the_command_reports_a_bad_archive_instead_of_raising(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("commerce_api.bucket_archive.get_settings", make_settings)
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(archive_of({"other/x": b"x"})))
    assert main(["import"]) == 1
    assert "unexpected archive member" in capsys.readouterr().err
