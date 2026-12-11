import logging
import re
import sys
from collections.abc import Mapping, MutableMapping

import structlog

from commerce_api.settings import LogLevel

_SENSITIVE_KEY = re.compile(
    r"pass(word)?|secret|token|authorization|cookie|session|otp|totp|api[_-]?key|"
    r"card|cvv|email|phone|mobile|address|dsn|database_url|redis_url",
    re.IGNORECASE,
)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"(?<!\d)(?:\+?\d[\d -]{8,}\d)(?!\d)")
_REDACTED = "[REDACTED]"


def _scrub(value: object) -> object:
    if isinstance(value, str):
        return _PHONE.sub(_REDACTED, _EMAIL.sub(_REDACTED, value))
    if isinstance(value, Mapping):
        return {
            str(k): _REDACTED if _SENSITIVE_KEY.search(str(k)) else _scrub(v)
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_scrub(item) for item in value]
    return value


def redact_pii(
    _logger: object, _method: str, event_dict: MutableMapping[str, object]
) -> MutableMapping[str, object]:
    """Structlog processor: drop values of sensitive keys and mask emails/phones in text."""
    for key in list(event_dict):
        if _SENSITIVE_KEY.search(key):
            event_dict[key] = _REDACTED
        else:
            event_dict[key] = _scrub(event_dict[key])
    return event_dict


def configure_logging(level: LogLevel) -> None:
    """JSON logs to stdout (collected by Docker); PII is redacted right before rendering."""
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=level, force=True)
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.format_exc_info,
            redact_pii,
            # After redaction: the timestamp is generated, never PII, and an ISO date
            # would otherwise match the phone-number pattern.
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelNamesMapping()[level]),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stdout),
        cache_logger_on_first_use=True,
    )
