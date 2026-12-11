"""Create a Super Admin account (first install, or break-glass recovery).

    docker compose run --rm api python -m commerce_api.auth.bootstrap \\
        --email owner@example.com --name "Store Owner"

The password is prompted for without echo (or read from stdin when piped), never taken as an
argument, so it stays out of shell history and the process list. The account enrols its
authenticator on first sign-in, which the admin login enforces.
"""

import argparse
import asyncio
import getpass
import sys
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field

import httpx2
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from commerce_api import audit
from commerce_api.auth.accounts import normalize_email
from commerce_api.auth.breach import is_breached
from commerce_api.auth.passwords import hash_password, policy_violation
from commerce_api.db.enums import UserKind
from commerce_api.db.models import Role, User, UserRole
from commerce_api.resources import close_resources, open_resources
from commerce_api.settings import Settings, get_settings

SUPER_ADMIN_ROLE = "super_admin"


class BootstrapError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class NewAdmin:
    email: str
    full_name: str
    password: str = field(repr=False)


async def create_super_admin(
    db: AsyncSession, http: httpx2.AsyncClient, settings: Settings, new: NewAdmin
) -> uuid.UUID:
    email, password = normalize_email(new.email), new.password
    problem = policy_violation(password, email=email)
    if problem is not None:
        raise BootstrapError(problem)
    if settings.PASSWORD_BREACH_CHECK and await is_breached(http, password):
        msg = "this password has appeared in a data breach; choose another"
        raise BootstrapError(msg)
    if await db.scalar(select(User.id).where(User.email == email, User.deleted_at.is_(None))):
        msg = f"an account already exists for {email}"
        raise BootstrapError(msg)
    role_id = await db.scalar(select(Role.id).where(Role.key == SUPER_ADMIN_ROLE))
    if role_id is None:
        msg = "the super_admin role is missing: run the migrations first"
        raise BootstrapError(msg)
    user = User(
        email=email,
        full_name=new.full_name,
        password_hash=await hash_password(password),
        kind=UserKind.STAFF,
    )
    db.add(user)
    await db.flush()
    db.add(UserRole(user_id=user.id, role_id=role_id))
    audit.record(
        db,
        audit.RequestMeta(ip=None, user_agent="bootstrap-cli", request_id=None),
        audit.AuditEvent(
            action="auth.admin.bootstrapped",
            entity_type="user",
            entity_id=user.id,
            actor_user_id=None,
            after={"role": SUPER_ADMIN_ROLE},
        ),
    )
    await db.commit()
    return user.id


def _read_password() -> str:
    if not sys.stdin.isatty():
        return sys.stdin.readline().rstrip("\n")
    first = getpass.getpass("Password: ")
    if getpass.getpass("Repeat password: ") != first:
        msg = "passwords do not match"
        raise BootstrapError(msg)
    return first


async def _run(settings: Settings, new: NewAdmin) -> uuid.UUID:
    resources = open_resources(settings)
    try:
        async with resources.sessions() as db:
            return await create_super_admin(db, resources.http, settings, new)
    finally:
        await close_resources(resources)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="commerce_api.auth.bootstrap", description=__doc__)
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", required=True, help="full name")
    args = parser.parse_args(argv)
    email, name = str(args.email), str(args.name).strip()
    try:
        password = _read_password()
        user_id = asyncio.run(_run(get_settings(), NewAdmin(email, name, password)))
    except BootstrapError as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 1
    sys.stdout.write(f"created super admin {user_id}; enrol an authenticator at first sign-in\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
