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


def test_category_migration_keeps_photos_in_renamed_categories() -> None:
    import uuid

    from sqlalchemy import text

    from app.db.models import DEFAULT_CATEGORIES

    cfg = _config()
    command.downgrade(cfg, "0003")
    engine = get_engine()
    with engine.begin() as conn:
        user = uuid.uuid4()
        lib = uuid.uuid4()
        conn.execute(text("INSERT INTO users (id, cognito_sub) VALUES (:u, :s)"), {"u": user, "s": f"mig-{user}"})
        conn.execute(
            text("INSERT INTO libraries (id, name, kind, owner_user_id) VALUES (:l, 'Mine', 'personal', :u)"),
            {"l": lib, "u": user},
        )
        for old in ("Architecture", "Screenshots", "Animals"):
            conn.execute(
                text(
                    "INSERT INTO assets (id, library_id, uploaded_by, original_filename, display_filename, "
                    "storage_key, mime_type, media_type, file_size, sha256, status, category_id) "
                    "VALUES (:id, :l, :u, 'a.jpg', 'a.jpg', :k, 'image/jpeg', 'image', 1, :sha, 'approved', "
                    "(SELECT id FROM categories WHERE name = :c))"
                ),
                {"id": uuid.uuid4(), "l": lib, "u": user, "k": f"k/{old}", "sha": old.ljust(64, "0")[:64], "c": old},
            )
    command.upgrade(cfg, "head")
    with engine.begin() as conn:
        names = set(conn.scalars(text("SELECT name FROM categories")).all())
        moved = sorted(
            conn.scalars(
                text("SELECT c.name FROM assets a JOIN categories c ON c.id = a.category_id WHERE a.library_id = :l"),
                {"l": lib},
            ).all()
        )
        conn.execute(text("DELETE FROM assets WHERE library_id = :l"), {"l": lib})
        conn.execute(text("DELETE FROM libraries WHERE id = :l"), {"l": lib})
        conn.execute(text("DELETE FROM users WHERE id = :u"), {"u": user})
    assert names == set(DEFAULT_CATEGORIES)
    assert moved == ["Documents & screenshots", "Other animals", "Places & travel"]


def test_label_migration_approves_waiting_photos() -> None:
    import uuid

    from sqlalchemy import text

    cfg = _config()
    command.downgrade(cfg, "0004")
    engine = get_engine()
    user, lib = uuid.uuid4(), uuid.uuid4()
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO users (id, cognito_sub) VALUES (:u, :s)"), {"u": user, "s": f"mig-{user}"})
        conn.execute(
            text("INSERT INTO libraries (id, name, kind, owner_user_id) VALUES (:l, 'Mine', 'personal', :u)"),
            {"l": lib, "u": user},
        )
        for status in ("ready_for_review", "rejected", "needs_ai_setup"):
            conn.execute(
                text(
                    "INSERT INTO assets (id, library_id, uploaded_by, original_filename, display_filename, "
                    "storage_key, mime_type, media_type, file_size, sha256, status) "
                    "VALUES (:id, :l, :u, 'a.jpg', 'a.jpg', :k, 'image/jpeg', 'image', 1, :sha, :st)"
                ),
                {
                    "id": uuid.uuid4(),
                    "l": lib,
                    "u": user,
                    "k": f"k5/{status}",
                    "sha": status.ljust(64, "0")[:64],
                    "st": status,
                },
            )
    command.upgrade(cfg, "head")
    with engine.begin() as conn:
        statuses = sorted(conn.scalars(text("SELECT status FROM assets WHERE library_id = :l"), {"l": lib}).all())
        locations = set(conn.scalars(text("SELECT location FROM assets WHERE library_id = :l"), {"l": lib}).all())
        conn.execute(text("DELETE FROM assets WHERE library_id = :l"), {"l": lib})
        conn.execute(text("DELETE FROM libraries WHERE id = :l"), {"l": lib})
        conn.execute(text("DELETE FROM users WHERE id = :u"), {"u": user})
    assert statuses == ["approved", "needs_ai_setup", "rejected"]
    assert locations == {None}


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


def test_cors_allows_patch_for_captions(client: TestClient) -> None:
    preflight = client.options(
        "/api/assets/00000000-0000-0000-0000-000000000000",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "PATCH"},
    )
    assert preflight.status_code == 200
    assert "PATCH" in preflight.headers["access-control-allow-methods"]


def test_errors_do_not_leak_details(client: TestClient) -> None:
    response = client.get("/api/assets/not-a-uuid", headers={"Authorization": "Bearer x"})
    assert response.status_code in {401, 422}
    assert "Traceback" not in response.text
