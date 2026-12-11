import secrets
import time
import uuid

_VERSION_7 = 0x70
_VARIANT_RFC_9562 = 0x80


def uuid7() -> uuid.UUID:
    """RFC 9562 UUIDv7: 48-bit Unix-ms timestamp + 74 random bits; time-ordered, index friendly.

    Postgres 18's `uuidv7()` is the server default; this produces IDs before a flush.
    """
    unix_ms = time.time_ns() // 1_000_000
    raw = bytearray(unix_ms.to_bytes(6, "big") + secrets.token_bytes(10))
    raw[6] = (raw[6] & 0x0F) | _VERSION_7
    raw[8] = (raw[8] & 0x3F) | _VARIANT_RFC_9562
    return uuid.UUID(bytes=bytes(raw))


def uuid7_unix_ms(value: uuid.UUID) -> int:
    """Timestamp embedded in a UUIDv7, in Unix milliseconds."""
    return int.from_bytes(value.bytes[:6], "big")
