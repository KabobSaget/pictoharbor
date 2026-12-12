"""Migrations, security headers and CORS."""

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import inspect

from app.db.session import get_engine
from tests.conftest import ROOT, TEST_DB


def _config() -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.attributes["database_url"] = TEST_DB
    return cfg


def test_migrations_downgrade_and_upgrade_cleanly() -> None:
    cfg = _config()
    command.downgrade(cfg, "base")
    assert set(inspect(get_engine()).get_table_names()) <= {"alembic_version"}
    command.upgrade(cfg, "head")
    tables = set(inspect(get_engine()).get_table_names())
    assert {"users", "libraries", "library_members", "assets", "ai_analyses", "audit_events"} <= tables


def test_models_match_migrations() -> None:
    command.check(_config())  # raises if models and migrations have drifted


def test_single_migration_head() -> None:
    assert len(ScriptDirectory.from_config(_config()).get_heads()) == 1


def test_security_headers(client: TestClient) -> None:
    headers = client.get("/api/health").headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "no-referrer"
    assert "default-src 'none'" in headers["content-security-policy"]
    assert headers["cache-control"] == "no-store"


def test_cors_allows_only_configured_origin(client: TestClient) -> None:
    ok = client.options(
        "/api/me",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    bad = client.options(
        "/api/me",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in bad.headers


def test_errors_do_not_leak_details(client: TestClient) -> None:
    response = client.get("/api/assets/not-a-uuid", headers={"Authorization": "Bearer x"})
    assert response.status_code in {401, 422}
    assert "Traceback" not in response.text
