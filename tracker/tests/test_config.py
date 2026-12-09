import pytest
from sqlalchemy.pool import NullPool

from tracker.config import load_settings
from tracker.db.session import engine_options, make_engine


@pytest.fixture(autouse=True)
def clean_env(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # no .env found
    for name in ("DATABASE_URL", "RAW_ARCHIVE_DIR", "VERCEL"):
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize(
    "given",
    ["postgres://u:pw@host.example/db?sslmode=require", "postgresql://u:pw@host.example/db?sslmode=require"],
)
def test_hosted_postgres_urls_use_the_installed_psycopg_driver(monkeypatch, given):
    monkeypatch.setenv("DATABASE_URL", given)

    assert load_settings(require_api=False).database_url == (
        "postgresql+psycopg://u:pw@host.example/db?sslmode=require"
    )


def test_explicit_driver_and_sqlite_urls_are_kept(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:pw@h/db")
    assert load_settings(require_api=False).database_url == "postgresql+psycopg://u:pw@h/db"
    monkeypatch.setenv("DATABASE_URL", "sqlite:///x.db")
    assert load_settings(require_api=False).database_url == "sqlite:///x.db"


def test_repr_never_shows_the_database_password(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:s3cret-pw@host.example/db")
    monkeypatch.setenv("CRON_SECRET", "cron-token-value")

    text = repr(load_settings(require_api=False))

    assert "s3cret-pw" not in text
    assert "cron-token-value" not in text
    assert "host.example" in text


@pytest.mark.parametrize("value", ["off", "OFF", "none"])
def test_raw_archive_can_be_turned_off(monkeypatch, value):
    monkeypatch.setenv("RAW_ARCHIVE_DIR", value)

    assert load_settings(require_api=False).raw_archive_dir is None


def test_raw_archive_default_and_custom(monkeypatch):
    assert load_settings(require_api=False).raw_archive_dir == "data/raw"
    monkeypatch.setenv("RAW_ARCHIVE_DIR", "/srv/archive")
    assert load_settings(require_api=False).raw_archive_dir == "/srv/archive"


def test_serverless_postgres_engine_does_not_pool(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")

    engine = make_engine("postgresql+psycopg://u:pw@host.example/db")

    assert isinstance(engine.pool, NullPool)


def test_long_running_postgres_engine_pools_and_checks_connections():
    engine = make_engine("postgresql+psycopg://u:pw@host.example/db")

    assert not isinstance(engine.pool, NullPool)
    assert engine.pool._pre_ping



def test_postgres_engine_never_prepares_statements_so_poolers_work(monkeypatch):
    # PgBouncer in transaction mode (Neon, Supabase poolers) breaks psycopg's prepared statements.
    url = "postgresql+psycopg://u:pw@host.example/db"
    assert engine_options(url)["connect_args"] == {"prepare_threshold": None}
    monkeypatch.setenv("VERCEL", "1")
    assert engine_options(url)["connect_args"] == {"prepare_threshold": None}
    assert "connect_args" not in engine_options("sqlite:///x.db")


def test_cron_secret_empty_means_none(monkeypatch):
    monkeypatch.setenv("CRON_SECRET", "")
    assert load_settings(require_api=False).cron_secret is None
    monkeypatch.setenv("CRON_SECRET", "abc")
    assert load_settings(require_api=False).cron_secret == "abc"
