"""Test fixtures: a real PostgreSQL database, locally signed Cognito-style tokens."""

import base64
import hashlib
import io
import logging
import math
import os
import socket
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

TEST_DB = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://postgres@127.0.0.1:55432/pictoharbor_test")


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


# A real HTTP S3 emulator, so tests upload through presigned links exactly like a browser.
logging.getLogger("werkzeug").setLevel(logging.WARNING)
S3_PORT = _free_port()
S3_ENDPOINT = f"http://127.0.0.1:{S3_PORT}"
TEST_BUCKET = "pictoharbor-test"
os.environ.update(
    {
        "ENVIRONMENT": "test",
        "DATABASE_URL": TEST_DB,
        "COGNITO_USER_POOL_ID": "us-west-2_TESTPOOL",
        "COGNITO_APP_CLIENT_ID": "test-client-id",
        "AI_PROVIDER": "none",
        "S3_ENDPOINT_URL": S3_ENDPOINT,
        "S3_BUCKET": TEST_BUCKET,
        "SQS_ENDPOINT_URL": S3_ENDPOINT,
        "QUEUE_PREFIX": "pictoharbor-test",
        "AWS_ACCESS_KEY_ID": "test",
        "AWS_SECRET_ACCESS_KEY": "test",
        "AWS_DEFAULT_REGION": "us-west-2",
    }
)

import httpx  # noqa: E402
import jwt  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from moto.server import ThreadedMotoServer  # noqa: E402
from PIL import Image  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.auth.cognito import CognitoTokenVerifier  # noqa: E402
from app.auth.deps import get_verifier  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.db.session import get_engine, get_sessionmaker  # noqa: E402
from app.main import app  # noqa: E402
from app.services.ai import AIProvider  # noqa: E402
from app.services.jobs import publish_pending  # noqa: E402
from app.services.queues import QUEUES, get_queue_client, make_sqs_client, queue_name  # noqa: E402
from app.services.s3_setup import configure_bucket  # noqa: E402
from app.services.sqs_setup import configure_queues  # noqa: E402
from app.services.storage import get_storage, make_client  # noqa: E402
from worker.runner import Worker  # noqa: E402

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


def heic_bytes(color: str = "orange", size: tuple[int, int] = (320, 240)) -> bytes:
    """A real HEIC photo, like an iPhone makes."""
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="HEIF")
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


@pytest.fixture(scope="session", autouse=True)
def s3_server() -> Iterator[None]:
    server = ThreadedMotoServer(ip_address="127.0.0.1", port=S3_PORT, verbose=False)
    server.start()
    get_storage.cache_clear()
    get_queue_client.cache_clear()
    yield
    server.stop()


@pytest.fixture
def s3() -> Any:
    return make_client(S3_ENDPOINT, "us-west-2")


@pytest.fixture(autouse=True)
def bucket(s3_server: None) -> Iterator[None]:
    client = make_client(S3_ENDPOINT, "us-west-2")
    configure_bucket(
        client,
        TEST_BUCKET,
        region="us-west-2",
        allowed_origins=["http://localhost:5173"],
        deleted_version_days=30,
        abandoned_upload_days=3,
        enforce_https=False,
    )
    yield
    for upload_ in client.list_multipart_uploads(Bucket=TEST_BUCKET).get("Uploads", []):
        client.abort_multipart_upload(Bucket=TEST_BUCKET, Key=upload_["Key"], UploadId=upload_["UploadId"])
    versions = client.list_object_versions(Bucket=TEST_BUCKET)
    doomed = [
        {"Key": v["Key"], "VersionId": v["VersionId"]}
        for v in versions.get("Versions", []) + versions.get("DeleteMarkers", [])
    ]
    if doomed:
        client.delete_objects(Bucket=TEST_BUCKET, Delete={"Objects": doomed})


@pytest.fixture(autouse=True)
def queues(s3_server: None) -> Iterator[Any]:
    client = make_sqs_client(S3_ENDPOINT, "us-west-2")
    configure_queues(client, "pictoharbor-test")
    yield client
    # Fresh queues for every test (SQS allows only one purge a minute).
    for queue in QUEUES:
        for dead_letter in (False, True):
            url = client.get_queue_url(QueueName=queue_name("pictoharbor-test", queue, dead_letter=dead_letter))
            client.delete_queue(QueueUrl=url["QueueUrl"])


class JobRunner:
    """Runs the real worker against the emulated queues, synchronously, for tests."""

    def __init__(self) -> None:
        self.provider: AIProvider | None = None

    def worker(self, **kwargs: Any) -> Worker:
        return Worker(get_sessionmaker(), get_queue_client(), get_storage(), self.provider, get_settings(), **kwargs)

    def run(self, worker: Worker | None = None) -> int:
        publish_pending(get_sessionmaker(), get_queue_client())
        worker = worker or self.worker()
        total = 0
        while handled := worker.poll_once(wait_seconds=0):
            total += handled
        return total


RUNNER = JobRunner()


@pytest.fixture(autouse=True)
def jobs_runner() -> Iterator[JobRunner]:
    RUNNER.provider = None
    yield RUNNER
    RUNNER.provider = None


def stored_keys(client: Any) -> list[str]:
    """Current (visible) objects in the test bucket."""
    return sorted(o["Key"] for o in client.list_objects_v2(Bucket=TEST_BUCKET).get("Contents", []))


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


PART_SIZE = 8 * 1024 * 1024


def part_checksums(data: bytes, part_size: int = PART_SIZE) -> list[str]:
    count = max(1, math.ceil(len(data) / part_size))
    return [
        base64.b64encode(hashlib.sha256(data[i * part_size : (i + 1) * part_size]).digest()).decode()
        for i in range(count)
    ]


def start_upload(
    client: TestClient, sub: str, library_id: str, data: bytes, name: str = "photo.jpg", **overrides: Any
) -> Any:
    body = {
        "filename": name,
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "part_checksums": part_checksums(data),
        **overrides,
    }
    return client.post(f"/api/libraries/{library_id}/uploads", headers=auth(sub), json=body)


def put_parts(data: bytes, parts: list[dict[str, Any]], part_size: int = PART_SIZE) -> None:
    for part in parts:
        n = part["part_number"]
        chunk = data[(n - 1) * part_size : n * part_size]
        response = httpx.put(part["url"], content=chunk, headers=part["headers"])
        assert response.status_code == 200, response.text


def upload(client: TestClient, sub: str, library_id: str, data: bytes, name: str = "photo.jpg") -> dict[str, Any]:
    """Full browser-style upload: start, PUT each part to S3, complete."""
    started = start_upload(client, sub, library_id, data, name)
    assert started.status_code == 200, started.text
    body = started.json()
    if body["duplicate"]:
        return {"id": body["asset_id"], "duplicate": True, "filename": name}
    put_parts(data, body["parts"])
    done = client.post(f"/api/uploads/{body['upload_id']}/complete", headers=auth(sub))
    assert done.status_code == 200, done.text
    result = done.json()
    RUNNER.run()  # the background worker processes the new photo
    return {
        "id": result["asset"]["id"],
        "duplicate": result["duplicate"],
        "filename": result["asset"]["original_filename"],
        "upload_id": body["upload_id"],
    }
