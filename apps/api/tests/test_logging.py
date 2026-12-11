import json
import re

import pytest
import structlog

from commerce_api.logging import configure_logging, redact_pii


def test_sensitive_keys_are_redacted() -> None:
    event = redact_pii(
        None, "info", {"event": "login", "password": "hunter2", "Authorization": "x"}
    )
    assert event == {"event": "login", "password": "[REDACTED]", "Authorization": "[REDACTED]"}


def test_emails_and_phones_masked_in_free_text_and_nested_values() -> None:
    event = redact_pii(
        None,
        "info",
        {
            "event": "contact from jane.doe@example.com",
            "extra": {"note": "call +91 98765 43210", "session_id": "abc"},
            "items": ["ok", "a@b.co"],
        },
    )
    assert event == {
        "event": "contact from [REDACTED]",
        "extra": {"note": "call [REDACTED]", "session_id": "[REDACTED]"},
        "items": ["ok", "[REDACTED]"],
    }


def test_non_string_values_pass_through() -> None:
    assert redact_pii(None, "info", {"status": 200, "ok": True}) == {"status": 200, "ok": True}


def test_configure_logging_is_idempotent() -> None:
    configure_logging("DEBUG")
    configure_logging("INFO")


def test_timestamps_survive_redaction(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    structlog.get_logger("t").info("tick", phone="+91 98765 43210")
    line = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T[\d:.]+Z", line["timestamp"])
    assert line["phone"] == "[REDACTED]"
