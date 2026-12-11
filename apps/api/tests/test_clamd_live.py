"""The scanner client against a real clamd (the compose `clamav` service). Skipped unless
TEST_CLAMAV_ADDR (host:port) is set."""

import io

import pytest
from PIL import Image

from commerce_api.media.scanner import ClamdScanner, ScannerUnavailableError, Verdict
from tests.conftest import integration_env
from tests.support import EICAR


@pytest.fixture
def scanner() -> ClamdScanner:
    host, _, port = integration_env("TEST_CLAMAV_ADDR").rpartition(":")
    return ClamdScanner(host, int(port))


def _png() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (64, 64), (10, 20, 30)).save(buffer, format="PNG")
    return buffer.getvalue()


async def test_clean_image_passes(scanner: ClamdScanner) -> None:
    assert await scanner.scan(_png()) is Verdict.CLEAN


async def test_eicar_is_detected(scanner: ClamdScanner) -> None:
    assert await scanner.scan(EICAR) is Verdict.INFECTED


async def test_largest_allowed_upload_is_scanned(scanner: ClamdScanner) -> None:
    assert await scanner.scan(bytes(25 * 1024 * 1024)) is Verdict.CLEAN


async def test_stream_over_the_daemon_limit_fails_closed(scanner: ClamdScanner) -> None:
    with pytest.raises(ScannerUnavailableError):
        await scanner.scan(bytes(31 * 1024 * 1024))
