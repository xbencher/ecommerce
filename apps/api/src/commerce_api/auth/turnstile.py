from typing import Final

import httpx2
import structlog
from pydantic import BaseModel, ConfigDict, ValidationError

log = structlog.get_logger(__name__)

_VERIFY_URL: Final = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
MAX_TOKEN_LENGTH: Final = 2048

# Cloudflare's documented test secrets: they always pass (or always fail) and echo no action.
TEST_SECRETS: Final = frozenset(
    {
        "1x0000000000000000000000000000000AA",
        "2x0000000000000000000000000000000AA",
        "3x0000000000000000000000000000000AA",
    }
)


class _SiteverifyResponse(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)
    success: bool
    action: str | None = None


async def verify_turnstile(
    client: httpx2.AsyncClient,
    *,
    secret: str,
    token: str,
    remote_ip: str | None,
    action: str,
) -> bool:
    """Server-side Turnstile validation. Fails closed: if Cloudflare cannot be reached the
    challenge counts as failed, because the forms it guards are the brute-force targets.
    The action must match the widget's, so a token solved on one form is useless on another."""
    form = {"secret": secret, "response": token}
    if remote_ip is not None:
        form["remoteip"] = remote_ip
    try:
        response = await client.post(_VERIFY_URL, data=form)
        response.raise_for_status()
        result = _SiteverifyResponse.model_validate_json(response.content)
    except (httpx2.HTTPError, ValidationError) as exc:
        log.warning("auth.turnstile_unavailable", error=type(exc).__name__)
        return False
    if result.action is None:
        # Only the test secrets answer without an action; settings reject them when deployed.
        return result.success and secret in TEST_SECRETS
    return result.success and result.action == action
