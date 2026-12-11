"""Reading raw upload bodies without trusting the sender's size."""

from fastapi import Request

from commerce_api.errors import ApiError


async def read_capped(request: Request, limit: int, too_large: ApiError) -> bytes:
    """Stream the body, stopping at `limit` bytes instead of buffering whatever is sent."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise too_large
    received = bytearray()
    async for chunk in request.stream():
        received.extend(chunk)
        if len(received) > limit:
            raise too_large
    return bytes(received)
