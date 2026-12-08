"""Vercel entrypoint: the platform serves the FastAPI ``app`` from this file.

Locally use ``uvicorn tracker.api.main:app`` or ``docker compose up`` instead.
"""

from tracker.api.main import app

__all__ = ["app"]
