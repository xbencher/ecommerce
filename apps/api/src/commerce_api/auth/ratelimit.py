import hashlib
from dataclasses import dataclass
from typing import Final

import structlog
from fastapi import status
from redis.asyncio import Redis

from commerce_api.errors import ApiError

log = structlog.get_logger(__name__)

# Fixed window, atomic: INCR + first-hit expiry + remaining TTL in one round trip.
_FIXED_WINDOW: Final = """
local current = redis.call('INCR', KEYS[1])
if current == 1 then
  redis.call('PEXPIRE', KEYS[1], ARGV[1])
end
return {current, redis.call('PTTL', KEYS[1])}
"""
_SCRIPT_RESULT_LENGTH: Final = 2  # {count, ttl_ms}


@dataclass(frozen=True, slots=True)
class Limit:
    name: str
    max_hits: int
    window_seconds: int


LOGIN_PER_IP: Final = Limit("login-ip", 20, 300)
LOGIN_PER_EMAIL: Final = Limit("login-email", 10, 900)
SIGNUP_PER_IP: Final = Limit("signup-ip", 5, 3600)
REFRESH_PER_IP: Final = Limit("refresh-ip", 60, 60)
TOTP_PER_USER: Final = Limit("totp-user", 10, 300)
PASSWORD_CHANGE_PER_USER: Final = Limit("password-user", 5, 900)
# Account email: bounded per address too, so nobody can flood a stranger's inbox.
VERIFY_RESEND_PER_USER: Final = Limit("verify-resend-user", 3, 3600)
VERIFY_PER_IP: Final = Limit("verify-ip", 30, 600)
RECOVERY_PER_IP: Final = Limit("recovery-ip", 10, 3600)
RECOVERY_PER_EMAIL: Final = Limit("recovery-email", 3, 3600)
RESET_PER_IP: Final = Limit("reset-ip", 20, 600)
INVITE_PER_IP: Final = Limit("invite-ip", 20, 600)


class RateLimiter:
    def __init__(self, redis: Redis) -> None:
        self._script = redis.register_script(_FIXED_WINDOW)

    async def hit(self, limit: Limit, identifier: str) -> None:
        """Count one attempt; raise 429 with Retry-After once the window is exhausted.
        Identifiers are hashed so emails and IPs never appear in Redis keys."""
        digest = hashlib.sha256(identifier.encode()).hexdigest()[:32]
        result = await self._script(
            keys=[f"rl:{limit.name}:{digest}"], args=[limit.window_seconds * 1000]
        )
        count, ttl_ms = _pair(result)
        if count > limit.max_hits:
            retry_after = max(1, -(-ttl_ms // 1000))
            log.warning("security.rate_limited", limit=limit.name, retry_after=retry_after)
            raise ApiError(
                status.HTTP_429_TOO_MANY_REQUESTS,
                "rate_limited",
                "Too many attempts. Please wait and try again.",
                headers={"Retry-After": str(retry_after)},
            )


def _pair(result: object) -> tuple[int, int]:
    if (
        isinstance(result, list)
        and len(result) == _SCRIPT_RESULT_LENGTH
        and all(isinstance(value, int) for value in result)
    ):
        return int(result[0]), int(result[1])
    msg = "unexpected rate-limit script result"
    raise TypeError(msg)
