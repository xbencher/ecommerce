import pytest
from pydantic import ValidationError

from tests.conftest import PRODUCTION_ENV, make_settings


def test_valid_settings_parse_origins() -> None:
    settings = make_settings()
    assert settings.cors_origins == ["http://localhost:3000", "http://localhost:3001"]
    assert settings.expose_api_docs is True


def test_secrets_are_not_rendered() -> None:
    settings = make_settings()
    assert "secret" not in repr(settings)


def test_rejects_non_asyncpg_database_url() -> None:
    with pytest.raises(ValidationError, match="postgresql\\+asyncpg"):
        make_settings(DATABASE_URL="postgresql://app:secret@db:5432/commerce")


def test_rejects_invalid_redis_url() -> None:
    with pytest.raises(ValidationError):
        make_settings(REDIS_URL="http://not-redis")


def test_rejects_empty_origin_list() -> None:
    with pytest.raises(ValidationError):
        make_settings(CORS_ALLOWED_ORIGINS=" , ")


def test_production_requires_https_origins() -> None:
    with pytest.raises(ValidationError, match="https"):
        make_settings(ENVIRONMENT="production", CORS_ALLOWED_ORIGINS="http://shop.example.com")


def test_production_hides_api_docs() -> None:
    settings = make_settings(**PRODUCTION_ENV)
    assert settings.expose_api_docs is False


def test_production_rejects_turnstile_test_keys_and_disabled_breach_check() -> None:
    with pytest.raises(ValidationError, match="Cloudflare test key"):
        make_settings(
            **{**PRODUCTION_ENV, "TURNSTILE_SECRET_KEY": "1x0000000000000000000000000000000AA"}
        )
    with pytest.raises(ValidationError, match="PASSWORD_BREACH_CHECK"):
        make_settings(**{**PRODUCTION_ENV, "PASSWORD_BREACH_CHECK": "false"})


@pytest.mark.parametrize("key", ["", "0" * 63, "G" * 64, "A" * 64])
def test_totp_key_must_be_256_bit_hex(key: str) -> None:
    with pytest.raises(ValidationError, match="TOTP_ENCRYPTION_KEY"):
        make_settings(TOTP_ENCRYPTION_KEY=key)


def test_previous_totp_key_is_checked() -> None:
    with pytest.raises(ValidationError, match="TOTP_ENCRYPTION_KEY_PREVIOUS must be 64"):
        make_settings(TOTP_ENCRYPTION_KEY_PREVIOUS="abc")
    with pytest.raises(ValidationError, match="must differ"):
        make_settings(TOTP_ENCRYPTION_KEY_PREVIOUS="0" * 64)
    keys = make_settings(TOTP_ENCRYPTION_KEY_PREVIOUS="1" * 64).totp_keys
    assert keys.previous == bytes.fromhex("1" * 64)
    assert keys.current == bytes.fromhex("0" * 64)


def test_alerts_token_is_optional_but_long() -> None:
    assert make_settings().ALERTS_TOKEN is None
    assert make_settings(ALERTS_TOKEN="").ALERTS_TOKEN is None
    too_short = "t" * 31
    with pytest.raises(ValidationError, match="ALERTS_TOKEN must be at least 32"):
        make_settings(ALERTS_TOKEN=too_short)


def test_admin_ip_allowlist_parses_cidrs() -> None:
    settings = make_settings(ADMIN_IP_ALLOWLIST="10.0.0.0/8, 2001:db8::/32")
    assert [str(n) for n in settings.ADMIN_IP_ALLOWLIST] == ["10.0.0.0/8", "2001:db8::/32"]
    with pytest.raises(ValidationError):
        make_settings(ADMIN_IP_ALLOWLIST="not-an-ip")


def test_rejects_unknown_environment() -> None:
    with pytest.raises(ValidationError):
        make_settings(ENVIRONMENT="prod")


def test_razorpay_keys_come_together_and_live_in_production() -> None:
    with pytest.raises(ValidationError, match="together"):
        make_settings(RAZORPAY_KEY_ID="rzp_test_EXAMPLEONLY0001")
    local = make_settings()
    assert local.RAZORPAY_KEY_ID is None
    without = {k: v for k, v in PRODUCTION_ENV.items() if not k.startswith("RAZORPAY")}
    with pytest.raises(ValidationError, match="required outside local"):
        make_settings(**without)
    with pytest.raises(ValidationError, match="live Razorpay keys"):
        make_settings(**{**PRODUCTION_ENV, "RAZORPAY_KEY_ID": "rzp_test_EXAMPLEONLY0001"})
    with pytest.raises(ValidationError, match="truncated"):
        make_settings(**{**PRODUCTION_ENV, "RAZORPAY_KEY_SECRET": "short"})
    assert make_settings(**PRODUCTION_ENV).RAZORPAY_KEY_ID == "rzp_live_EXAMPLEONLY0001"


def test_blank_razorpay_variables_mean_unset() -> None:
    """Compose passes unset optional variables as empty strings."""
    blank = {"RAZORPAY_KEY_ID": "", "RAZORPAY_KEY_SECRET": " ", "RAZORPAY_WEBHOOK_SECRET": ""}
    settings = make_settings(**blank)
    assert settings.RAZORPAY_KEY_ID is None
    assert settings.RAZORPAY_KEY_SECRET is None
