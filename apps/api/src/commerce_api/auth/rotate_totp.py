"""Re-encrypt every stored TOTP secret under the current key, after a key rotation.

    1. Set TOTP_ENCRYPTION_KEY_PREVIOUS to the old key and TOTP_ENCRYPTION_KEY to a new one,
       then restart the API. Sign-ins keep working: old secrets open with the previous key,
       and each one is moved onto the new key the next time its owner signs in.
    2. docker compose run --rm api python -m commerce_api.auth.rotate_totp
    3. When it reports `remaining 0`, remove TOTP_ENCRYPTION_KEY_PREVIOUS and restart.

Rows are handled in small batches, each in its own transaction, under a row lock, so the
command can run while the store is open and can be re-run safely.
"""

import argparse
import asyncio
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api.auth import totp
from commerce_api.db.models import User
from commerce_api.resources import close_resources, open_resources
from commerce_api.settings import Settings, get_settings

if TYPE_CHECKING:
    import uuid

log = structlog.get_logger(__name__)

BATCH = 100


@dataclass(slots=True)
class Rotation:
    moved: int = 0
    current: int = 0
    # Opens with neither key: a tampered row or a lost key; its owner must re-enrol.
    unreadable: int = 0


def _reseal(user: User, keys: totp.TotpKeys, result: Rotation) -> None:
    blob = user.totp_secret_encrypted
    if blob is None:
        return
    try:
        opened = totp.decrypt_secret(keys, user.id, blob)
    except totp.TotpSecretError:
        result.unreadable += 1
        log.warning("security.totp_secret_undecryptable", user_id=str(user.id))
        return
    if not opened.stale:
        result.current += 1
        return
    user.totp_secret_encrypted = totp.encrypt_secret(keys.current, user.id, opened.secret)
    result.moved += 1


async def rotate(db: AsyncSession, keys: totp.TotpKeys) -> Rotation:
    result = Rotation()
    after: uuid.UUID | None = None
    while True:
        query = select(User).where(User.totp_secret_encrypted.is_not(None))
        if after is not None:
            query = query.where(User.id > after)
        users = list(await db.scalars(query.order_by(User.id).limit(BATCH).with_for_update()))
        for user in users:
            _reseal(user, keys, result)
        await db.commit()
        if len(users) < BATCH:
            log.info(
                "security.totp_rotated",
                moved=result.moved,
                current=result.current,
                unreadable=result.unreadable,
            )
            return result
        after = users[-1].id


async def _run(settings: Settings) -> Rotation:
    resources = open_resources(settings)
    try:
        async with resources.sessions() as db:
            return await rotate(db, settings.totp_keys)
    finally:
        await close_resources(resources)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="commerce_api.auth.rotate_totp", description=__doc__)
    parser.parse_args(argv)
    settings = get_settings()
    if settings.TOTP_ENCRYPTION_KEY_PREVIOUS is None:
        sys.stderr.write("error: set TOTP_ENCRYPTION_KEY_PREVIOUS to the key being replaced\n")
        return 1
    result = asyncio.run(_run(settings))
    sys.stdout.write(
        f"moved {result.moved}, already current {result.current}, "
        f"unreadable {result.unreadable}, remaining {result.unreadable}\n"
    )
    return 0 if result.unreadable == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
