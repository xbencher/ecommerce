import hashlib
import io
import json
import uuid
from datetime import timedelta
from typing import override

import httpx2
import pytest
from pydantic import TypeAdapter, ValidationError

from commerce_api.auth import bootstrap, passwords, totp
from commerce_api.auth.accounts import LOCKOUT_THRESHOLD, lockout_duration, normalize_email
from commerce_api.auth.breach import is_breached
from commerce_api.auth.deps import require_permission
from commerce_api.auth.schemas import Email
from commerce_api.auth.tokens import TokenKind, new_token, token_digest, token_kind
from commerce_api.auth.turnstile import verify_turnstile

CF_DUMMY_KEY = "1x0000000000000000000000000000000AA"
CF_LIVE_KEY = "0x4AAAAAAA-real"
CHALLENGE = "tok"


# ---------------------------------------------------------------- tokens


def test_tokens_are_prefixed_random_and_recognised() -> None:
    token = new_token(TokenKind.REFRESH)
    assert token.startswith("crt_")
    assert len(token) == 4 + 43
    assert token != new_token(TokenKind.REFRESH)
    assert token_kind(token) is TokenKind.REFRESH
    assert token_kind(new_token(TokenKind.ACCESS)) is TokenKind.ACCESS
    assert token_kind("crt_short") is None
    assert token_kind("xyz_" + "a" * 43) is None
    assert token_digest(token) == hashlib.sha256(token.encode()).digest()


# ---------------------------------------------------------------- passwords


@pytest.mark.parametrize(
    ("password", "problem"),
    [
        ("short", "at least 12"),
        ("x" * 129, "at most 128"),
        ("jane@example.com", "email"),
        ("JANE@example.com", "email"),
        ("jane", "at least 12"),
        ("a perfectly fine passphrase", None),
    ],
)
def test_password_policy(password: str, problem: str | None) -> None:
    result = passwords.policy_violation(password, email="jane@example.com")
    if problem is None:
        assert result is None
    else:
        assert result is not None
        assert problem in result


def test_password_policy_rejects_local_part() -> None:
    assert passwords.policy_violation("averylongname1", email="averylongname1@x.io") is not None


async def test_hash_verify_and_normalisation() -> None:
    hashed = await passwords.hash_password("Café au lait please")
    assert hashed.startswith("$argon2id$v=19$m=65536,t=3,p=4$")
    # NFKC: the precomposed form verifies against the decomposed one.
    assert await passwords.verify_password(hashed, "Café au lait please")
    assert not await passwords.verify_password(hashed, "Cafe au lait please")
    assert not await passwords.verify_password(None, "anything at all")
    assert not await passwords.verify_password("not-a-hash", "anything at all")
    assert not passwords.needs_rehash(hashed)
    assert passwords.needs_rehash("not-a-hash")
    weak = "$argon2id$v=19$m=1024,t=1,p=1$c29tZXNhbHQ$ZmFrZWhhc2hmYWtlaGFzaGZha2VoYXNoZmFrZQ"
    assert passwords.needs_rehash(weak)


# ---------------------------------------------------------------- lockout


def test_lockout_backoff_is_exponential_and_capped() -> None:
    assert lockout_duration(LOCKOUT_THRESHOLD - 1) == timedelta(0)
    assert lockout_duration(LOCKOUT_THRESHOLD) == timedelta(seconds=30)
    assert lockout_duration(LOCKOUT_THRESHOLD + 1) == timedelta(seconds=60)
    assert lockout_duration(LOCKOUT_THRESHOLD + 3) == timedelta(seconds=240)
    assert lockout_duration(LOCKOUT_THRESHOLD + 50) == timedelta(hours=1)


def test_normalize_email() -> None:
    assert normalize_email("  Jane@Example.COM ") == "jane@example.com"


# ---------------------------------------------------------------- breach check


def _hibp(password: str, *, count: int) -> httpx2.MockTransport:
    digest = hashlib.sha1(password.encode(), usedforsecurity=False).hexdigest().upper()
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        assert request.url.path == f"/range/{digest[:5]}"
        assert request.headers["Add-Padding"] == "true"
        body = f"0000000000000000000000000000000000A:3\r\n{digest[5:]}:{count}\r\n"
        return httpx2.Response(200, text=body)

    return httpx2.MockTransport(handler)


async def test_breach_check_matches_suffix_only() -> None:
    async with httpx2.AsyncClient(transport=_hibp("hunter2hunter2", count=12)) as client:
        assert await is_breached(client, "hunter2hunter2")
    async with httpx2.AsyncClient(transport=_hibp("hunter2hunter2", count=0)) as client:
        # Padding entries carry a zero count.
        assert not await is_breached(client, "hunter2hunter2")


async def test_breach_check_fails_open() -> None:
    def down(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(503)

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(down)) as client:
        assert not await is_breached(client, "anything goes here")


# ---------------------------------------------------------------- turnstile


def _turnstile(body: object, status: int = 200) -> httpx2.MockTransport:
    def handler(request: httpx2.Request) -> httpx2.Response:
        form = dict(item.split("=", 1) for item in request.content.decode().split("&"))
        assert form["response"] == CHALLENGE
        assert form["remoteip"] == "203.0.113.9"
        return httpx2.Response(status, text=json.dumps(body))

    return httpx2.MockTransport(handler)


@pytest.mark.parametrize(
    ("secret", "body", "status", "expected"),
    [
        (CF_LIVE_KEY, {"success": True, "action": "customer-login"}, 200, True),
        (CF_LIVE_KEY, {"success": True, "action": "admin-login"}, 200, False),
        (CF_LIVE_KEY, {"success": False, "action": "customer-login"}, 200, False),
        (CF_LIVE_KEY, {"success": True}, 200, False),
        (CF_DUMMY_KEY, {"success": True}, 200, True),
        (CF_LIVE_KEY, {"unexpected": "shape"}, 200, False),
        (CF_LIVE_KEY, {"success": True, "action": "customer-login"}, 500, False),
    ],
)
async def test_turnstile_verification(
    secret: str, body: object, status: int, *, expected: bool
) -> None:
    async with httpx2.AsyncClient(transport=_turnstile(body, status)) as client:
        result = await verify_turnstile(
            client, secret=secret, token=CHALLENGE, remote_ip="203.0.113.9", action="customer-login"
        )
    assert result is expected


# ---------------------------------------------------------------- TOTP


def test_totp_secret_encryption_is_bound_to_the_user() -> None:
    key = bytes(range(32))
    owner, other = uuid.uuid4(), uuid.uuid4()
    secret = totp.new_secret()
    blob = totp.encrypt_secret(key, owner, secret)
    assert secret.encode() not in blob
    assert totp.decrypt_secret(totp.TotpKeys(key), owner, blob) == totp.Opened(secret, stale=False)
    with pytest.raises(totp.TotpSecretError):
        totp.decrypt_secret(totp.TotpKeys(key), other, blob)
    with pytest.raises(totp.TotpSecretError):
        totp.decrypt_secret(totp.TotpKeys(bytes(32)), owner, blob)


def test_totp_secret_opens_with_the_previous_key_during_rotation() -> None:
    old, new = bytes(range(32)), bytes(range(1, 33))
    owner, secret = uuid.uuid4(), totp.new_secret()
    blob = totp.encrypt_secret(old, owner, secret)
    rotating = totp.TotpKeys(current=new, previous=old)
    assert totp.decrypt_secret(rotating, owner, blob) == totp.Opened(secret, stale=True)
    resealed = totp.encrypt_secret(rotating.current, owner, secret)
    assert totp.decrypt_secret(rotating, owner, resealed) == totp.Opened(secret, stale=False)
    # Once the previous key is retired, only resealed secrets open.
    with pytest.raises(totp.TotpSecretError):
        totp.decrypt_secret(totp.TotpKeys(new), owner, blob)


def test_provisioning_uri() -> None:
    secret = totp.new_secret()
    assert len(secret) == 32  # 160 bits
    uri = totp.provisioning_uri(secret, account="a@b.co", issuer="Maison")
    assert uri.startswith(f"otpauth://totp/Maison:a%40b.co?secret={secret}")
    assert "issuer=Maison" in uri


# ---------------------------------------------------------------- permissions


def test_require_permission_rejects_unknown_keys() -> None:
    with pytest.raises(ValueError, match="unknown permission"):
        require_permission("orders:teleport")
    with pytest.raises(ValueError, match="unknown permission"):
        require_permission()
    assert callable(require_permission("orders:read"))


class _Terminal(io.StringIO):
    @override
    def isatty(self) -> bool:
        return True


def test_bootstrap_cli_prompts_twice_and_rejects_a_mismatch(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    answers = iter(["first passphrase here", "second passphrase here"])
    monkeypatch.setattr("sys.stdin", _Terminal())
    monkeypatch.setattr("getpass.getpass", lambda _prompt: next(answers))
    assert bootstrap.main(["--email", "a@b.co", "--name", "Owner"]) == 1
    assert "do not match" in capsys.readouterr().err


@pytest.mark.parametrize("address", ["jane@example.com", "jäne@exämple.in"])
def test_email_addresses_are_accepted(address: str) -> None:
    assert TypeAdapter(Email).validate_python(address) == address.lower()


@pytest.mark.parametrize(
    "address",
    ["x<y@example.com", "a,b@example.com", 'a"b@example.com', "a b@example.com", "ab@example"],
)
def test_addresses_no_mail_header_can_carry_are_refused(address: str) -> None:
    with pytest.raises(ValidationError):
        TypeAdapter(Email).validate_python(address)
