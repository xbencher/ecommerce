import unicodedata
from typing import Final

import anyio
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

MIN_LENGTH: Final = 12
MAX_LENGTH: Final = 128

# RFC 9106 "low memory" profile: Argon2id, t=3, m=64 MiB, p=4. Above the OWASP minimum
# (m=19 MiB, t=2) while keeping one hash around 50-100 ms on a server core.
_hasher: Final = PasswordHasher(
    time_cost=3, memory_cost=64 * 1024, parallelism=4, hash_len=32, salt_len=16, type=Type.ID
)
# Each hash holds 64 MiB: at most this many run at once per process, so a login flood queues
# instead of exhausting memory. Requests beyond it wait; rate limits bound the queue.
_hash_slots: Final = anyio.CapacityLimiter(4)


def normalize(password: str) -> str:
    """NFKC so the same passphrase typed on different keyboards verifies (NIST 800-63B)."""
    return unicodedata.normalize("NFKC", password)


def policy_violation(password: str, *, email: str) -> str | None:
    """NIST 800-63B: length only, no composition rules; reject the account's own email."""
    normalized = normalize(password)
    if len(normalized) < MIN_LENGTH:
        return f"Use at least {MIN_LENGTH} characters."
    if len(normalized) > MAX_LENGTH:
        return f"Use at most {MAX_LENGTH} characters."
    local_part = email.split("@", 1)[0]
    if email and (normalized.lower() == email or normalized.lower() == local_part):
        return "Your password cannot be your email address."
    return None


async def hash_password(password: str) -> str:
    async with _hash_slots:
        return await anyio.to_thread.run_sync(_hasher.hash, normalize(password))


def _verify(stored_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(stored_hash, normalize(password))
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


# Verified against when the account does not exist, so the response time does not reveal
# whether an email is registered.
_DUMMY_HASH: Final = _hasher.hash("dummy-password-for-constant-time")


async def verify_password(stored_hash: str | None, password: str) -> bool:
    async with _hash_slots:
        if stored_hash is None:
            await anyio.to_thread.run_sync(_verify, _DUMMY_HASH, password)
            return False
        return await anyio.to_thread.run_sync(_verify, stored_hash, password)


def needs_rehash(stored_hash: str) -> bool:
    """True when the stored hash used weaker parameters than the current policy."""
    try:
        return _hasher.check_needs_rehash(stored_hash)
    except InvalidHashError:
        return True
