import pytest
from sqlalchemy import create_engine

from app.config import Settings, settings
from app.core.enums import DataMode

def test_settings_initialization():
    assert settings.SERVICE_NAME == "airfare-index-api"
    assert settings.VERSION == "1.0.0"
    assert settings.DATA_MODE in [DataMode.LIVE, DataMode.HISTORICAL, DataMode.SYNTHETIC]
    assert isinstance(settings.CORS_ORIGINS, list)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (
            "postgresql://user:pass@db.example/app",
            "postgresql+psycopg2://user:pass@db.example/app",
        ),
        (
            "postgres://user:pass@db.example/app",
            "postgresql+psycopg2://user:pass@db.example/app",
        ),
        (
            "postgresql+psycopg2://user:pass@db.example/app?sslmode=require",
            "postgresql+psycopg2://user:pass@db.example/app?sslmode=require",
        ),
        (
            "postgresql://user:pass@db.example/app?sslmode=require",
            "postgresql+psycopg2://user:pass@db.example/app?sslmode=require",
        ),
    ],
)
def test_postgres_url_uses_psycopg2_and_preserves_query_options(url, expected):
    assert Settings(DATABASE_URL=url).DATABASE_URL == expected


def test_postgres_url_already_using_psycopg2_is_unchanged():
    url = "postgresql+psycopg2://user:pass@db.example/app"
    assert Settings(DATABASE_URL=url).DATABASE_URL == url


def test_sqlite_url_is_unchanged():
    assert Settings(DATABASE_URL="sqlite:///./app.db").DATABASE_URL == "sqlite:///./app.db"


def test_neon_ssl_url_is_accepted_by_sqlalchemy_without_connecting():
    url = Settings(
        DATABASE_URL=(
            "postgresql+psycopg2://user:pass@ep.example.neon.tech/app"
            "?sslmode=require"
        )
    ).DATABASE_URL
    engine = create_engine(url, pool_pre_ping=True)
    try:
        assert engine.url.drivername == "postgresql+psycopg2"
        assert engine.url.query["sslmode"] == "require"
        assert engine.pool._pre_ping is True
    finally:
        engine.dispose()
