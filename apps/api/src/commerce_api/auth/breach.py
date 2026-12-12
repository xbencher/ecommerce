import hashlib
from typing import Final

import httpx2
import structlog

from commerce_api.auth.passwords import normalize

log = structlog.get_logger(__name__)

_RANGE_URL: Final = "https://api.pwnedpasswords.com/range/"
_PREFIX_LENGTH: Final = 5


async def is_breached(client: httpx2.AsyncClient, password: str) -> bool:
    """Have I Been Pwned k-anonymity lookup: only the first 5 hex characters of the SHA-1 leave
    the server, and padding hides the response size. Fails open (logged): an outage of a third
    party must not block signups, and the length policy still applies."""
    # SHA-1 is fixed by the HIBP range protocol and is not used for security here (ADR 0015).
    digest = (
        hashlib.sha1(  # nosemgrep: insecure-hash-algorithm-sha1
            normalize(password).encode(), usedforsecurity=False
        )
        .hexdigest()
        .upper()
    )
    prefix, suffix = digest[:_PREFIX_LENGTH], digest[_PREFIX_LENGTH:]
    try:
        response = await client.get(_RANGE_URL + prefix, headers={"Add-Padding": "true"})
        response.raise_for_status()
    except httpx2.HTTPError as exc:
        log.warning("auth.breach_check_unavailable", error=type(exc).__name__)
        return False
    for line in response.text.splitlines():
        candidate, _, count = line.strip().partition(":")
        if candidate == suffix and count.strip().isdigit() and int(count) > 0:
            return True
    return False
