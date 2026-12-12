"""SMTP delivery for the outbox (aiosmtplib). One connection per email: volumes are small,
and a fresh connection never inherits a half-broken session."""

from typing import TYPE_CHECKING, Final

import aiosmtplib

from commerce_api.notifications.sender import DeliveryError
from commerce_worker.config import WorkerConfig

if TYPE_CHECKING:
    from email.message import EmailMessage

    Email = EmailMessage[str, str]

_TIMEOUT_SECONDS: Final = 20
# 5xx replies mean the server will never take this message as it is.
_PERMANENT_FROM: Final = 500


class SmtpMailer:
    def __init__(self, config: WorkerConfig) -> None:
        self._config = config

    async def send(self, message: "Email") -> None:
        config = self._config
        password = None if config.SMTP_PASSWORD is None else config.SMTP_PASSWORD.get_secret_value()
        try:
            await aiosmtplib.send(
                message,
                hostname=config.SMTP_HOST,
                port=config.SMTP_PORT,
                username=config.SMTP_USERNAME,
                password=password,
                use_tls=config.SMTP_SECURITY == "tls",
                start_tls=config.SMTP_SECURITY == "starttls",
                timeout=_TIMEOUT_SECONDS,
            )
        except aiosmtplib.SMTPRecipientsRefused as exc:
            reason = "recipient_refused"
            raise DeliveryError(reason, permanent=True) from exc
        except aiosmtplib.SMTPResponseException as exc:
            permanent = exc.code >= _PERMANENT_FROM
            reason = f"smtp_{exc.code}"
            raise DeliveryError(reason, permanent=permanent) from exc
        except ValueError as exc:
            # aiosmtplib refuses an address it cannot use; retrying the same message never helps.
            reason = "address_invalid"
            raise DeliveryError(reason, permanent=True) from exc
        except (aiosmtplib.SMTPException, OSError) as exc:
            raise DeliveryError(type(exc).__name__, permanent=False) from exc
