"""Migration runner for deployed environments: `python -m commerce_api.db.migrate upgrade`.

Reads MIGRATOR_DATABASE_URL (schema owner). The API process never has these credentials.
"""

import argparse
import sys
from typing import Annotated, Literal, Self

from alembic import command
from alembic.config import Config
from pydantic import Field, PostgresDsn, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from commerce_api.settings import Environment

_DEPLOYED = frozenset({"staging", "production"})


class MigrationSettings(BaseSettings):
    model_config = SettingsConfigDict(case_sensitive=True, extra="ignore", frozen=True)

    ENVIRONMENT: Environment
    MIGRATOR_DATABASE_URL: Annotated[SecretStr, Field(min_length=1)]

    @model_validator(mode="after")
    def _validate_url(self) -> Self:
        if (
            PostgresDsn(self.MIGRATOR_DATABASE_URL.get_secret_value()).scheme
            != "postgresql+asyncpg"
        ):
            msg = "MIGRATOR_DATABASE_URL must use the postgresql+asyncpg scheme"
            raise ValueError(msg)
        return self


def alembic_config(database_url: str) -> Config:
    """Programmatic config: the URL goes in attributes, not the ini (no % interpolation,
    nothing written to disk)."""
    config = Config()
    config.set_main_option("script_location", "commerce_api.db:migrations")
    config.attributes["database_url"] = database_url
    return config


Command = Literal["upgrade", "downgrade", "current", "check", "history"]
_COMMANDS: dict[str, Command] = {
    "upgrade": "upgrade",
    "downgrade": "downgrade",
    "current": "current",
    "check": "check",
    "history": "history",
}


def run(action: Command, revision: str, settings: MigrationSettings) -> None:
    config = alembic_config(settings.MIGRATOR_DATABASE_URL.get_secret_value())
    match action:
        case "upgrade":
            command.upgrade(config, revision)
        case "downgrade":
            if settings.ENVIRONMENT in _DEPLOYED:
                msg = "downgrade is disabled in deployed environments: restore a backup instead"
                raise SystemExit(msg)
            command.downgrade(config, revision)
        case "current":
            command.current(config, verbose=True)
        case "check":
            command.check(config)
        case "history":
            command.history(config)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m commerce_api.db.migrate")
    parser.add_argument("action", choices=sorted(_COMMANDS))
    parser.add_argument("revision", nargs="?", default="head")
    args = parser.parse_args(argv)
    run(_COMMANDS[str(args.action)], str(args.revision), MigrationSettings())


if __name__ == "__main__":
    main(sys.argv[1:])
