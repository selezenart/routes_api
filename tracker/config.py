"""Settings from environment variables, with a local ``.env`` file as a fallback."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import find_dotenv, load_dotenv
from sqlalchemy.engine import make_url

DEFAULT_DATABASE_URL = "sqlite:///tracker.db"
DEFAULT_RAW_ARCHIVE_DIR = "data/raw"  # git-ignored
DEFAULT_CORS_ORIGINS = "http://localhost:5173"  # dashboard dev server


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Settings:
    client_id: str
    api_key: str
    database_url: str
    raw_archive_dir: str | None = DEFAULT_RAW_ARCHIVE_DIR  # None: do not archive
    cors_origins: tuple[str, ...] = (DEFAULT_CORS_ORIGINS,)
    cron_secret: str | None = None  # bearer token for POST /internal/collect (Vercel cron)

    def __repr__(self) -> str:  # keep secrets out of logs and tracebacks
        url = make_url(self.database_url).render_as_string(hide_password=True)
        return (
            f"Settings(client_id=***, api_key=***, database_url={url!r}, "
            f"raw_archive_dir={self.raw_archive_dir!r}, cors_origins={self.cors_origins!r}, "
            "cron_secret=***)"
        )


def load_settings(*, require_api: bool = True) -> Settings:
    load_dotenv(find_dotenv(usecwd=True))
    client_id = os.environ.get("DB_CLIENT_ID", "")
    api_key = os.environ.get("DB_API_KEY", "")
    if require_api and not (client_id and api_key):
        raise ConfigError(
            "Missing DB_CLIENT_ID and/or DB_API_KEY. Copy .env.example to .env and fill "
            "them in, or set them as environment variables."
        )
    return Settings(
        client_id=client_id,
        api_key=api_key,
        database_url=_database_url(os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL),
        raw_archive_dir=_archive_dir(os.environ.get("RAW_ARCHIVE_DIR") or DEFAULT_RAW_ARCHIVE_DIR),
        cors_origins=_origins(os.environ.get("CORS_ORIGINS") or DEFAULT_CORS_ORIGINS),
        cron_secret=os.environ.get("CRON_SECRET") or None,
    )


def _origins(value: str) -> tuple[str, ...]:
    """Comma-separated list of allowed browser origins, e.g. the deployed dashboard URL."""
    return tuple(origin.strip() for origin in value.split(",") if origin.strip())


def _database_url(url: str) -> str:
    """Hosted Postgres (Neon, Supabase) hands out postgres:// URLs; use the installed psycopg 3."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def _archive_dir(value: str) -> str | None:
    """Folder for raw API responses, or None ("off") where there is no persistent disk."""
    return None if value.strip().lower() in ("off", "none") else value
