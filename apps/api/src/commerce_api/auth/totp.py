import hmac
import os
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final

import pyotp
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from redis.asyncio import Redis

_NONCE_BYTES: Final = 12
_STEP_SECONDS: Final = 30
_CODE_RE: Final = re.compile(r"^\d{6}$")
# Accept the previous and next 30 s step for clock drift (RFC 6238 §5.2).
_DRIFT_STEPS: Final = (0, -1, 1)


class TotpSecretError(Exception):
    """The stored secret could not be decrypted (wrong key or tampered row)."""


@dataclass(frozen=True, slots=True)
class TotpKeys:
    """The current AES-256-GCM key, and during a rotation the one it replaces. Secrets are
    always sealed with `current`; `previous` only opens rows not yet re-encrypted."""

    current: bytes
    previous: bytes | None = None


@dataclass(frozen=True, slots=True)
class Opened:
    secret: str
    # Sealed with the previous key: re-encrypt it under the current one.
    stale: bool


def new_secret() -> str:
    """160-bit base32 secret, the RFC 4226 recommended length."""
    return pyotp.random_base32()


def _aad(user_id: uuid.UUID) -> bytes:
    # Binding the ciphertext to its owner stops a secret being copied onto another account.
    return b"totp:" + user_id.bytes


def encrypt_secret(key: bytes, user_id: uuid.UUID, secret: str) -> bytes:
    nonce = os.urandom(_NONCE_BYTES)
    return nonce + AESGCM(key).encrypt(nonce, secret.encode(), _aad(user_id))


def decrypt_secret(keys: TotpKeys, user_id: uuid.UUID, blob: bytes) -> Opened:
    """The GCM tag authenticates the key as well as the row, so trying the current key and
    then the previous one cannot open a secret with the wrong key."""
    for key, stale in ((keys.current, False), (keys.previous, True)):
        plain = None if key is None else _open(key, user_id, blob)
        if plain is not None:
            return Opened(secret=plain, stale=stale)
    raise TotpSecretError


def _open(key: bytes, user_id: uuid.UUID, blob: bytes) -> str | None:
    nonce, ciphertext = blob[:_NONCE_BYTES], blob[_NONCE_BYTES:]
    try:
        return AESGCM(key).decrypt(nonce, ciphertext, _aad(user_id)).decode()
    except InvalidTag:
        return None


def provisioning_uri(secret: str, *, account: str, issuer: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=account, issuer_name=issuer)


async def verify_code(redis: Redis, user_id: uuid.UUID, secret: str, code: str) -> bool:
    """Constant-time check of a 6-digit code. A matched time step is claimed in Redis with
    SET NX, so each code works once: a shoulder-surfed or phished code cannot be replayed."""
    if not _CODE_RE.fullmatch(code):
        return False
    totp = pyotp.TOTP(secret)
    current = totp.timecode(datetime.now(UTC))
    for offset in _DRIFT_STEPS:
        counter = current + offset
        if hmac.compare_digest(totp.generate_otp(counter), code):
            claimed = await redis.set(
                f"auth:totp-used:{user_id}:{counter}",
                b"1",
                nx=True,
                ex=_STEP_SECONDS * (len(_DRIFT_STEPS) + 1),
            )
            return claimed is True
    return False
