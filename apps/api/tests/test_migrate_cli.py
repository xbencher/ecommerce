import pytest
from pydantic import ValidationError

from commerce_api.db.migrate import MigrationSettings, alembic_config, run

URL = "postgresql+asyncpg://commerce_migrator:pw@127.0.0.1:1/commerce_test"


def test_settings_require_asyncpg_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("MIGRATOR_DATABASE_URL", "postgresql://x:y@h/db")
    with pytest.raises(ValidationError, match="asyncpg"):
        MigrationSettings()


def test_config_keeps_url_out_of_the_ini() -> None:
    config = alembic_config("postgresql+asyncpg://u:p%40ss@h/db")
    assert config.get_main_option("script_location") == "commerce_api.db:migrations"
    assert config.attributes["database_url"] == "postgresql+asyncpg://u:p%40ss@h/db"
    assert config.get_main_option("sqlalchemy.url") is None


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_downgrade_is_refused_in_deployed_environments(
    monkeypatch: pytest.MonkeyPatch, environment: str
) -> None:
    monkeypatch.setenv("ENVIRONMENT", environment)
    monkeypatch.setenv("MIGRATOR_DATABASE_URL", URL)
    with pytest.raises(SystemExit, match="restore a backup"):
        run("downgrade", "base", MigrationSettings())
