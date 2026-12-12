"""Test fixtures: a real PostgreSQL database, locally signed Cognito-style tokens."""

import io
import os
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

TEST_DB = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://postgres@127.0.0.1:55432/pictoharbor_test")
os.environ.update(
    {
        "ENVIRONMENT": "test",
        "DATABASE_URL": TEST_DB,
        "COGNITO_USER_POOL_ID": "us-west-2_TESTPOOL",
        "COGNITO_APP_CLIENT_ID": "test-client-id",
        "AI_PROVIDER": "none",
    }
)

import jwt  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.auth.cognito import CognitoTokenVerifier  # noqa: E402
from app.auth.deps import get_verifier  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.db.session import get_engine  # noqa: E402
from app.main import app  # noqa: E402
from app.services import storage as storage_module  # noqa: E402

ISSUER = "https://cognito-idp.us-west-2.amazonaws.com/us-west-2_TESTPOOL"
CLIENT_ID = "test-client-id"
KID = "test-key-1"
ROOT = Path(__file__).resolve().parent.parent

PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class StaticKeys:
    """Stands in for Cognito's JWKS endpoint."""

    def get_signing_key_from_jwt(self, token: str) -> Any:
        if jwt.get_unverified_header(token).get("kid") != KID:
            raise jwt.PyJWKClientError("unknown kid")
        return PRIVATE_KEY.public_key()


def make_token(
    sub: str,
    *,
    groups: list[str] | None = None,
    token_use: str = "access",
    client_id: str = CLIENT_ID,
    issuer: str = ISSUER,
    expires_in: int = 3600,
    key: Any = None,
    kid: str = KID,
    extra: dict[str, Any] | None = None,
) -> str:
    now = int(time.time())
    claims: dict[str, Any] = {
        "sub": sub,
        "iss": issuer,
        "iat": now,
        "exp": now + expires_in,
        "token_use": token_use,
    }
    if token_use == "access":
        claims["client_id"] = client_id
        claims["username"] = sub
    else:
        claims["aud"] = client_id
    if groups:
        claims["cognito:groups"] = groups
    claims.update(extra or {})
    return jwt.encode(claims, key or PRIVATE_KEY, algorithm="RS256", headers={"kid": kid})


def auth(sub: str, **kwargs: Any) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_token(sub, **kwargs)}"}


def jpeg_bytes(color: str = "red", size: tuple[int, int] = (64, 48), taken: str | None = None) -> bytes:
    im = Image.new("RGB", size, color)
    buf = io.BytesIO()
    exif = Image.Exif()
    if taken:
        exif[0x010F] = "TestCam"
        exif[0x0110] = "Model X"
        exif.get_ifd(0x8769)[36867] = taken
    im.save(buf, format="JPEG", exif=exif.tobytes())
    return buf.getvalue()


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> None:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.attributes["database_url"] = TEST_DB
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")


@pytest.fixture(autouse=True)
def clean_database() -> Iterator[None]:
    yield
    with get_engine().begin() as conn:
        tables = conn.execute(
            text(
                "select tablename from pg_tables where schemaname='public' "
                "and tablename not in ('alembic_version','categories')"
            )
        ).scalars()
        conn.execute(text("TRUNCATE " + ", ".join(tables) + " RESTART IDENTITY CASCADE"))


@pytest.fixture(autouse=True)
def tmp_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "storage"
    monkeypatch.setattr(storage_module, "_storage", storage_module.LocalStorage(root))
    return root


@pytest.fixture
def client() -> Iterator[TestClient]:
    app.dependency_overrides[get_verifier] = lambda: CognitoTokenVerifier(ISSUER, CLIENT_ID, StaticKeys())
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def settings() -> Any:
    return get_settings()


def new_sub() -> str:
    return str(uuid.uuid4())


def personal_library(client: TestClient, sub: str, **kwargs: Any) -> str:
    libs = client.get("/api/me", headers=auth(sub, **kwargs)).json()["libraries"]
    return str(next(lib["id"] for lib in libs if lib["kind"] == "personal"))


def family_library(client: TestClient, sub: str, **kwargs: Any) -> str:
    libs = client.get("/api/me", headers=auth(sub, **kwargs)).json()["libraries"]
    return str(next(lib["id"] for lib in libs if lib["kind"] == "family"))


def upload(client: TestClient, sub: str, library_id: str, data: bytes, name: str = "photo.jpg") -> dict[str, Any]:
    response = client.post(
        f"/api/libraries/{library_id}/assets",
        headers=auth(sub),
        files=[("files", (name, data, "image/jpeg"))],
    )
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body
