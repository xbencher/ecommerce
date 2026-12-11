"""Malware scanning of customer uploads with ClamAV's daemon (clamd).

Speaks clamd's INSTREAM command over TCP directly (a few lines, no client library): the bytes
are streamed in chunks, clamd answers `stream: OK` or `stream: <signature> FOUND`. Scanning
fails closed: if clamd cannot be reached or answers anything unexpected, the upload is refused.
"""

import struct
from dataclasses import dataclass
from enum import StrEnum
from typing import Final, Protocol

import anyio

_CHUNK: Final = 64 * 1024
_TIMEOUT_SECONDS: Final = 30
_MAX_REPLY: Final = 4096


class Verdict(StrEnum):
    CLEAN = "clean"
    INFECTED = "infected"


class ScannerUnavailableError(Exception):
    """clamd could not give a verdict; the caller must refuse the upload."""


class MalwareScanner(Protocol):
    async def scan(self, data: bytes) -> Verdict: ...


def parse_reply(reply: bytes) -> Verdict:
    text = reply.rstrip(b"\0\n").decode("utf-8", "replace")
    if text == "stream: OK":
        return Verdict.CLEAN
    if text.startswith("stream: ") and text.endswith(" FOUND"):
        return Verdict.INFECTED
    msg = "unexpected clamd reply"
    raise ScannerUnavailableError(msg)


@dataclass(frozen=True, slots=True)
class ClamdScanner:
    host: str
    port: int

    async def scan(self, data: bytes) -> Verdict:
        try:
            with anyio.fail_after(_TIMEOUT_SECONDS):
                async with await anyio.connect_tcp(self.host, self.port) as stream:
                    await stream.send(b"zINSTREAM\0")
                    for start in range(0, len(data), _CHUNK):
                        chunk = data[start : start + _CHUNK]
                        await stream.send(struct.pack(">I", len(chunk)) + chunk)
                    await stream.send(struct.pack(">I", 0))
                    reply = b""
                    while not reply.endswith(b"\0") and len(reply) < _MAX_REPLY:
                        reply += await stream.receive(_MAX_REPLY)
        except (OSError, TimeoutError, anyio.EndOfStream, anyio.BrokenResourceError) as exc:
            msg = "clamd unreachable"
            raise ScannerUnavailableError(msg) from exc
        return parse_reply(reply)
