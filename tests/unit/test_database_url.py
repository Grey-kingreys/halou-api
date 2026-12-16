"""Tests de DATABASE_URL_OVERRIDE : URL fournie par l'hébergeur et contrôle du mot de passe en production."""

import pytest
from pydantic import ValidationError

from app.core.config import Settings


STRONG_KEY = "k" * 64


def build(**values: object) -> Settings:
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


@pytest.mark.parametrize("scheme", ["postgresql", "postgres"])
def test_host_url_gets_the_async_driver(scheme: str) -> None:
    settings = build(DATABASE_URL_OVERRIDE=f"{scheme}://user:pw@db:5432/kumakaan")
    assert settings.DATABASE_URL == "postgresql+asyncpg://user:pw@db:5432/kumakaan"


def test_explicit_driver_and_sqlite_urls_are_kept() -> None:
    assert build(DATABASE_URL_OVERRIDE="postgresql+asyncpg://u:p@db/k").DATABASE_URL == "postgresql+asyncpg://u:p@db/k"
    assert build(DATABASE_URL_OVERRIDE="sqlite+aiosqlite:///x.db").DATABASE_URL == "sqlite+aiosqlite:///x.db"


def test_empty_override_falls_back_to_postgres_variables() -> None:
    settings = build(DATABASE_URL_OVERRIDE="", POSTGRES_HOST="db", POSTGRES_PASSWORD="pw")
    assert settings.DATABASE_URL_OVERRIDE is None
    assert settings.DATABASE_URL == "postgresql+asyncpg://kumakaan:pw@db:5432/kumakaan"


def test_production_accepts_override_without_postgres_password() -> None:
    settings = build(
        ENVIRONMENT="production",
        DEBUG=False,
        SECRET_KEY=STRONG_KEY,
        DATABASE_URL_OVERRIDE="postgresql://kumakaan:Strong-Db-Pass-1@db:5432/kumakaan",
    )
    assert settings.DATABASE_URL.startswith("postgresql+asyncpg://")


def test_production_refuses_weak_password_inside_override() -> None:
    with pytest.raises(ValidationError, match="DATABASE_URL_OVERRIDE"):
        build(
            ENVIRONMENT="production",
            DEBUG=False,
            SECRET_KEY=STRONG_KEY,
            POSTGRES_PASSWORD="Strong-Db-Pass-1",
            DATABASE_URL_OVERRIDE="postgresql://kumakaan:kumakaan@db:5432/kumakaan",
        )


def test_production_still_checks_postgres_password_without_override() -> None:
    with pytest.raises(ValidationError, match="POSTGRES_PASSWORD"):
        build(ENVIRONMENT="production", DEBUG=False, SECRET_KEY=STRONG_KEY, DATABASE_URL_OVERRIDE="")


def test_production_accepts_sqlite_override_without_password() -> None:
    settings = build(
        ENVIRONMENT="production", DEBUG=False, SECRET_KEY=STRONG_KEY, DATABASE_URL_OVERRIDE="sqlite+aiosqlite:///x.db"
    )
    assert settings.DATABASE_URL == "sqlite+aiosqlite:///x.db"
