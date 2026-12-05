from fastapi.testclient import TestClient

from tracker.api.main import create_app
from tracker.config import load_settings


def preflight(client, origin):
    return client.options(
        "/health", headers={"Origin": origin, "Access-Control-Request-Method": "GET"}
    )


def test_default_cors_origin_is_local_dashboard(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CORS_ORIGINS", raising=False)

    assert load_settings(require_api=False).cors_origins == ("http://localhost:5173",)


def test_cors_origins_from_env(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CORS_ORIGINS", "https://tracker.example.org, http://localhost:5173 ,")

    assert load_settings(require_api=False).cors_origins == (
        "https://tracker.example.org",
        "http://localhost:5173",
    )


def test_create_app_uses_given_origins():
    client = TestClient(create_app(lambda: None, cors_origins=["https://tracker.example.org"]))

    allowed = preflight(client, "https://tracker.example.org")
    blocked = preflight(client, "http://localhost:5173")

    assert allowed.headers.get("access-control-allow-origin") == "https://tracker.example.org"
    assert "access-control-allow-origin" not in blocked.headers
