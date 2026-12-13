"""Phase 5: free self-hosted setup (Garage storage, ElasticMQ queues, Ollama AI, recovery)."""

import base64
import io
import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select

from app.core.config import Settings
from app.db.models import OutboxEvent
from app.db.session import get_sessionmaker
from app.services import ai
from app.services.jobs import publish_pending, recover_stuck
from app.services.queues import QUEUES, get_queue_client, queue_name
from app.services.s3_setup import configure_compatible_bucket
from app.services.sqs_setup import (
    DEAD_LETTER_RETENTION,
    LONG_POLL_SECONDS,
    MAX_RECEIVE_COUNT,
    MESSAGE_RETENTION,
    VISIBILITY_TIMEOUT,
)
from app.services.storage import S3Storage, get_storage
from scripts import configure_selfhosted
from tests.conftest import ROOT, RUNNER, TEST_BUCKET, auth, jpeg_bytes, new_sub, personal_library, upload
from tests.test_workers import FakeProvider, job_for, upload_without_processing

SELFHOST = ROOT / "deploy" / "selfhost"
ANALYSIS_JSON = {
    "description": "A red barn beside a farm stand sign.",
    "category": "Architecture",
    "subject": "red barn",
    "tags": ["barn", "farm", "sign"],
    "visible_text": "FARM STAND",
    "confidence": 88,
}


def webp_bytes() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (64, 48), "red").save(out, format="WEBP")
    return out.getvalue()


# --- Ollama --------------------------------------------------------------------------------


def ollama_with(handler: Any) -> ai.OllamaProvider:
    return ai.OllamaProvider(
        "http://ollama:11434/", "qwen2.5vl:3b", 5, client=httpx.Client(transport=httpx.MockTransport(handler))
    )


def test_ollama_sends_a_jpeg_and_parses_the_answer() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"message": {"role": "assistant", "content": json.dumps(ANALYSIS_JSON)}})

    result = ollama_with(handler).analyze(webp_bytes(), "image/webp")

    assert seen["url"] == "http://ollama:11434/api/chat"
    body = seen["body"]
    assert (body["model"], body["stream"], body["format"]) == ("qwen2.5vl:3b", False, "json")
    assert body["options"]["temperature"] == 0
    sent = base64.b64decode(body["messages"][0]["images"][0])
    assert sent[:3] == b"\xff\xd8\xff"  # WebP converted to JPEG
    assert body["messages"][0]["content"] == ai.PROMPT
    assert (result.subject, result.visible_text, result.tags) == ("red barn", "FARM STAND", ["barn", "farm", "sign"])


def test_ollama_reports_a_missing_model_clearly() -> None:
    provider = ollama_with(lambda r: httpx.Response(404, json={"error": "model 'qwen2.5vl:3b' not found"}))
    with pytest.raises(ai.ProviderError, match="ModelNotPulled"):
        provider.analyze(jpeg_bytes(), "image/jpeg")


def test_ollama_errors_keep_only_the_error_type() -> None:
    def timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("secret details", request=request)

    with pytest.raises(ai.ProviderError) as caught:
        ollama_with(timeout).analyze(jpeg_bytes(), "image/jpeg")
    assert str(caught.value) == "ReadTimeout"

    with pytest.raises(ai.ProviderError, match="HTTP500"):
        ollama_with(lambda r: httpx.Response(500, text="boom")).analyze(jpeg_bytes(), "image/jpeg")
    with pytest.raises(ai.ProviderError, match="NoJSON"):
        ollama_with(lambda r: httpx.Response(200, json={"message": {"content": "a barn"}})).analyze(
            jpeg_bytes(), "image/jpeg"
        )
    with pytest.raises(ai.ProviderError, match="UnsupportedImageType"):
        ollama_with(lambda r: httpx.Response(200)).analyze(b"not an image", "image/webp")


def test_ollama_is_selected_by_settings() -> None:
    provider = ai.get_provider(Settings(ai_provider="ollama", ollama_model="moondream"))
    assert isinstance(provider, ai.OllamaProvider) and provider.model_id == "moondream"


# --- Garage-compatible storage -------------------------------------------------------------


class RecordingS3:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def create_multipart_upload(self, **kwargs: Any) -> dict[str, str]:
        self.calls.append(("create", kwargs))
        return {"UploadId": "u1"}

    def put_object(self, **kwargs: Any) -> None:
        self.calls.append(("put", kwargs))

    def generate_presigned_url(self, op: str, Params: dict[str, Any], ExpiresIn: int) -> str:
        self.calls.append((op, Params))
        return "https://files.example/x"


def test_garage_mode_sends_only_headers_garage_supports() -> None:
    s3 = RecordingS3()
    storage = S3Storage("b", s3, compatible_only=True)
    storage.create_multipart("k", "image/jpeg")
    storage.put("d", b"x", "image/webp")
    storage.presign_part("k", "u1", 1, "A" * 43 + "=", 60)
    for _, kwargs in s3.calls:
        assert not {"StorageClass", "ServerSideEncryption", "ChecksumAlgorithm", "ChecksumSHA256"} & set(kwargs)

    aws = RecordingS3()
    S3Storage("b", aws).presign_part("k", "u1", 1, "A" * 43 + "=", 60)
    assert aws.calls[0][1]["ChecksumSHA256"] == "A" * 43 + "="


def test_full_upload_works_in_garage_mode_and_still_checks_the_whole_file(
    client: TestClient, s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_storage(), "compatible_only", True)
    RUNNER.provider = FakeProvider()
    sub = new_sub()
    lib = personal_library(client, sub)
    photo = upload(client, sub, lib, jpeg_bytes("green"))
    asset = client.get(f"/api/assets/{photo['id']}", headers=auth(sub)).json()
    assert asset["status"] == "ready_for_review" and asset["thumbnail_url"]
    original = next(
        o["Key"] for o in s3.list_objects_v2(Bucket=TEST_BUCKET)["Contents"] if o["Key"].startswith("originals/")
    )
    head = s3.head_object(Bucket=TEST_BUCKET, Key=original)
    # No Intelligent-Tiering request (the test bucket's own default encryption still applies).
    assert head.get("StorageClass", "STANDARD") == "STANDARD"


def test_part_links_skip_the_checksum_header_in_garage_mode(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.conftest import start_upload

    monkeypatch.setattr(get_storage(), "compatible_only", True)
    sub = new_sub()
    lib = personal_library(client, sub)
    parts = start_upload(client, sub, lib, jpeg_bytes("blue"), "a.jpg").json()["parts"]
    assert parts[0]["headers"] == {"content-type": "application/octet-stream"}
    assert "x-amz-checksum-sha256" not in parts[0]["url"].lower()


def test_compatible_bucket_setup_applies_cors_and_upload_cleanup(s3: Any) -> None:
    configure_compatible_bucket(
        s3, TEST_BUCKET, allowed_origins=["https://pictoharbor.pixelpeaktools.com"], abandoned_upload_days=3
    )
    cors = s3.get_bucket_cors(Bucket=TEST_BUCKET)["CORSRules"][0]
    assert cors["AllowedOrigins"] == ["https://pictoharbor.pixelpeaktools.com"]
    rules = s3.get_bucket_lifecycle_configuration(Bucket=TEST_BUCKET)["Rules"]
    assert [r["AbortIncompleteMultipartUpload"]["DaysAfterInitiation"] for r in rules] == [3]
    with pytest.raises(RuntimeError, match="not found"):
        configure_compatible_bucket(s3, "no-such-bucket", allowed_origins=[], abandoned_upload_days=3)


# --- lost-message recovery -----------------------------------------------------------------


def outbox_rows(job_id: Any) -> list[OutboxEvent]:
    with get_sessionmaker()() as db:
        return list(db.scalars(select(OutboxEvent).where(OutboxEvent.job_id == job_id)).all())


def test_recovery_resends_a_job_whose_message_was_lost(client: TestClient) -> None:
    RUNNER.provider = FakeProvider()
    sub = new_sub()
    lib = personal_library(client, sub)
    photo = upload_without_processing(client, sub, lib, jpeg_bytes())
    job = job_for(photo)
    queues = get_queue_client()
    # The message was sent, then lost (for example the queue restarted before saving it).
    lost = queues.receive("analysis", wait_seconds=0)[0]
    queues.delete("analysis", lost["ReceiptHandle"])
    later = datetime.now(UTC) + timedelta(minutes=20)

    # Too soon: nothing happens.
    assert recover_stuck(get_sessionmaker(), queues, stale_seconds=900) == 0
    # After 15 minutes with an empty queue, the job is re-sent once and then processed.
    assert recover_stuck(get_sessionmaker(), queues, stale_seconds=900, now=later) == 1
    assert recover_stuck(get_sessionmaker(), queues, stale_seconds=900, now=later) == 0  # unsent copy pending
    assert len(outbox_rows(job.id)) == 2
    RUNNER.run()
    assert job_for(photo).status == "completed"


def test_recovery_leaves_jobs_alone_while_messages_are_still_queued(client: TestClient) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    photo = upload_without_processing(client, sub, lib, jpeg_bytes())
    later = datetime.now(UTC) + timedelta(hours=2)
    # The message is waiting in the queue (for example a long backlog on a slow CPU).
    assert recover_stuck(get_sessionmaker(), get_queue_client(), stale_seconds=900, now=later) == 0
    assert len(outbox_rows(job_for(photo).id)) == 1


def test_recovery_picks_up_a_crashed_job_once_its_claim_has_long_expired(client: TestClient) -> None:
    RUNNER.provider = FakeProvider()
    sub = new_sub()
    lib = personal_library(client, sub)
    photo = upload_without_processing(client, sub, lib, jpeg_bytes())
    job = job_for(photo)
    assert RUNNER.worker(worker_id="crashed")._claim(job.id)
    queues = get_queue_client()
    queues.delete("analysis", queues.receive("analysis", wait_seconds=0)[0]["ReceiptHandle"])  # message gone too
    later = datetime.now(UTC) + timedelta(minutes=30)
    assert recover_stuck(get_sessionmaker(), queues, stale_seconds=900, now=later) == 1
    assert publish_pending(get_sessionmaker(), queues) == 1


# --- self-hosted files ---------------------------------------------------------------------


def test_elasticmq_config_matches_the_app_queue_rules() -> None:
    conf = (SELFHOST / "elasticmq.conf").read_text()
    for queue in QUEUES:
        name = queue_name("pictoharbor", queue)
        dlq = queue_name("pictoharbor", queue, dead_letter=True)
        block = re.search(rf"\n  {re.escape(name)} \{{(.*?)\n  \}}", conf, re.S)
        assert block, name
        body = block.group(1)
        assert f"default-visibility-timeout = {VISIBILITY_TIMEOUT} seconds" in body
        assert f"receive-message-wait = {LONG_POLL_SECONDS} seconds" in body
        assert f"message-retention-period = {MESSAGE_RETENTION // 86400} days" in body
        assert f'name = "{dlq}", max-receive-count = {MAX_RECEIVE_COUNT}' in body
        assert f"{dlq} {{ message-retention-period = {DEAD_LETTER_RETENTION // 86400} days }}" in conf


def test_compose_keeps_every_service_off_the_internet_and_pins_images() -> None:
    compose = yaml.safe_load((SELFHOST / "compose.yaml").read_text())
    services = compose["services"]
    assert {"db", "garage", "queue", "ollama", "api", "worker", "tunnel", "backup"} <= set(services)
    for name, service in services.items():
        for port in service.get("ports", []):
            assert str(port).startswith("127.0.0.1:"), f"{name} publishes {port} beyond this PC"
        image = service.get("image", "")
        if image and not image.startswith("pictoharbor-"):
            assert ":" in image and not image.endswith(":latest"), f"{name} image not pinned: {image}"


def test_self_host_secrets_are_generated_and_never_committed() -> None:
    example = (SELFHOST / "env.example").read_text()
    for key in ("POSTGRES_PASSWORD", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        assert f"{key}=__GENERATED__" in example
    assert "TUNNEL_TOKEN=\n" in example
    ignored = (SELFHOST / ".gitignore").read_text().split()
    assert {".env", "garage.toml", "data/"} <= set(ignored)
    template = (SELFHOST / "garage.toml.template").read_text()
    assert "__RPC_SECRET__" in template and "__ADMIN_TOKEN__" in template
    settings_keys = {
        line.split("=", 1)[0].lower() for line in example.splitlines() if "=" in line and not line.startswith("#")
    }
    known = set(Settings.model_fields) | {
        "data_dir",
        "backup_dir",
        "tz",
        "backup_hour",
        "postgres_password",
        "aws_access_key_id",
        "aws_secret_access_key",
        "tunnel_token",
    }
    assert settings_keys <= known, settings_keys - known


# --- configure_selfhosted ------------------------------------------------------------------


def test_configure_selfhosted_refuses_real_aws(monkeypatch: pytest.MonkeyPatch, capsys: Any) -> None:
    monkeypatch.setattr(configure_selfhosted, "get_settings", lambda: Settings(s3_endpoint_url="", sqs_endpoint_url=""))
    assert configure_selfhosted.main() == 1
    assert "Refusing" in capsys.readouterr().err


def test_configure_selfhosted_checks_queues_and_the_ai_model(monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.conftest import S3_ENDPOINT

    settings = Settings(sqs_endpoint_url=S3_ENDPOINT, queue_prefix="pictoharbor-test")
    assert configure_selfhosted.check_queues(settings) == []
    assert "pictoharbor-nope-analysis" in configure_selfhosted.check_queues(
        Settings(sqs_endpoint_url=S3_ENDPOINT, queue_prefix="pictoharbor-nope")
    )

    def tags(url: str, timeout: float) -> httpx.Response:
        return httpx.Response(200, json={"models": [{"name": "moondream:latest"}]}, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", tags)
    assert configure_selfhosted.check_ollama(Settings(ollama_model="moondream")) is None
    problem = configure_selfhosted.check_ollama(Settings(ollama_model="qwen2.5vl:3b"))
    assert problem and "ollama pull qwen2.5vl:3b" in problem


def test_env_example_is_safe_for_bash_and_compose() -> None:
    """setup.sh sources .env with bash, so unquoted values must not contain spaces."""
    import re
    from pathlib import Path

    text = (Path(__file__).resolve().parents[1] / "deploy/selfhost/env.example").read_text()
    for line in text.splitlines():
        if not line or line.startswith("#") or "=" not in line:
            continue
        value = line.split("=", 1)[1]
        if " " in value:
            assert re.fullmatch(r'"[^"$`\\]*"', value), f"quote this value: {line}"
