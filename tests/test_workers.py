"""Phase 4: transactional outbox, SQS worker, retries, dead letters, recovery, Bedrock."""

import json
import os
import signal
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import boto3
import pytest
from botocore.config import Config
from botocore.stub import Stubber
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.models import AIAnalysis, Job, OutboxEvent, UploadSession
from app.db.session import get_sessionmaker
from app.services.ai import AnalysisResult, BedrockProvider, ProviderError
from app.services.jobs import publish_pending, retry_delay
from app.services.queues import QueueClient, get_queue_client
from app.services.sqs_setup import MAX_RECEIVE_COUNT, worker_access_policy
from tests.conftest import (
    RUNNER,
    S3_ENDPOINT,
    auth,
    jpeg_bytes,
    new_sub,
    personal_library,
    put_parts,
    start_upload,
    upload,
)


class FakeProvider:
    name = "fake"
    model_id = "fake-vision-1"

    def __init__(self, fail_times: int = 0, on_call: Any = None) -> None:
        self.fail_times = fail_times
        self.calls = 0
        self.on_call = on_call

    def analyze(self, image: bytes, mime_type: str) -> AnalysisResult:
        self.calls += 1
        if self.on_call:
            self.on_call()
        if self.calls <= self.fail_times:
            raise ProviderError("Timeout")
        return AnalysisResult(description="A test photo.", subject="Test", category="Everything else", tags=["test"])


def upload_without_processing(client: TestClient, sub: str, lib: str, data: bytes) -> str:
    """Complete an upload but don't run the worker (the API publishes to SQS in the background)."""
    body = start_upload(client, sub, lib, data).json()
    put_parts(data, body["parts"])
    done = client.post(f"/api/uploads/{body['upload_id']}/complete", headers=auth(sub))
    assert done.status_code == 200, done.text
    return str(done.json()["asset"]["id"])


def job_for(asset_id: str) -> Job:
    with get_sessionmaker()() as db:
        return db.scalars(
            select(Job).where(Job.asset_id == uuid.UUID(asset_id)).order_by(Job.created_at.desc())
        ).first()  # type: ignore[return-value]


def dead_letters(queues: Any) -> list[dict[str, Any]]:
    url = queues.get_queue_url(QueueName="pictoharbor-test-analysis-dlq")["QueueUrl"]
    messages = queues.receive_message(QueueUrl=url, MaxNumberOfMessages=10).get("Messages", [])
    return [json.loads(m["Body"]) for m in messages]


# --- transactional outbox ----------------------------------------------------------------


def test_upload_creates_job_and_outbox_entry_together(client: TestClient) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    photo = upload_without_processing(client, sub, lib, jpeg_bytes())
    job = job_for(photo)
    assert (job.kind, job.queue, job.status, job.max_attempts) == ("process_asset", "analysis", "queued", 3)
    with get_sessionmaker()() as db:
        event = db.scalars(select(OutboxEvent).where(OutboxEvent.job_id == job.id)).one()
    assert event.payload == {"job_id": str(job.id)}  # only the ID: no image data or personal details
    assert event.published_at is not None  # the API sent it right after the request


def test_outbox_keeps_jobs_while_sqs_is_down_and_sends_later(client: TestClient, monkeypatch: Any) -> None:
    from app.api.routes import uploads as upload_routes

    down = boto3.client(
        "sqs",
        region_name="us-west-2",
        endpoint_url="http://127.0.0.1:9",  # nothing listens here
        config=Config(retries={"max_attempts": 1}, connect_timeout=1, read_timeout=1),
    )
    monkeypatch.setattr(upload_routes, "get_queue_client", lambda: QueueClient(down, "pictoharbor-test"))
    RUNNER.provider = FakeProvider()
    sub = new_sub()
    lib = personal_library(client, sub)
    photo = upload_without_processing(client, sub, lib, jpeg_bytes())

    job = job_for(photo)
    with get_sessionmaker()() as db:
        event = db.scalars(select(OutboxEvent).where(OutboxEvent.job_id == job.id)).one()
    assert event.published_at is None and event.attempts == 1 and event.last_error

    # SQS is back: the sweep sends it and the worker processes the photo.
    assert publish_pending(get_sessionmaker(), get_queue_client()) == 1
    RUNNER.run()
    assert job_for(photo).status == "completed"
    assert client.get(f"/api/assets/{photo}", headers=auth(sub)).json()["status"] == "ready_for_review"


# --- duplicates, retries and dead letters --------------------------------------------------


def test_duplicate_message_saves_one_result(client: TestClient) -> None:
    provider = FakeProvider()
    RUNNER.provider = provider
    sub = new_sub()
    lib = personal_library(client, sub)
    photo = upload_without_processing(client, sub, lib, jpeg_bytes())
    job = job_for(photo)
    get_queue_client().send("analysis", {"job_id": str(job.id)})  # SQS can deliver twice
    assert RUNNER.run() == 2
    assert provider.calls == 1
    with get_sessionmaker()() as db:
        assert len(db.scalars(select(AIAnalysis).where(AIAnalysis.job_id == job.id)).all()) == 1


def test_failure_is_retried_after_30_seconds(client: TestClient, queues: Any) -> None:
    RUNNER.provider = FakeProvider(fail_times=1)
    sub = new_sub()
    lib = personal_library(client, sub)
    photo = upload_without_processing(client, sub, lib, jpeg_bytes())
    before = datetime.now(UTC)
    RUNNER.run()
    job = job_for(photo)
    assert (job.status, job.attempts, job.last_error) == ("queued", 1, "ProviderError: Timeout")
    assert job.next_attempt_at is not None
    assert 25 <= (job.next_attempt_at - before).total_seconds() <= 35
    # The message is hidden until the retry time, so nothing is picked up now.
    assert RUNNER.run() == 0
    asset = client.get(f"/api/assets/{photo}", headers=auth(sub)).json()
    assert asset["status"] == "queued" and asset["job"]["attempts"] == 1 and asset["job"]["error"] is None


def test_retry_schedule_is_30s_then_2min() -> None:
    assert retry_delay(1) == timedelta(seconds=30)
    assert retry_delay(2) == timedelta(seconds=120)


def test_final_failure_goes_to_dead_letter_queue(
    client: TestClient, queues: Any, settings: Any, monkeypatch: Any
) -> None:
    monkeypatch.setattr(settings, "job_retry_delays_seconds", "0,0")
    RUNNER.provider = FakeProvider(fail_times=99)
    sub = new_sub()
    lib = personal_library(client, sub)
    photo = upload_without_processing(client, sub, lib, jpeg_bytes())
    RUNNER.run()
    job = job_for(photo)
    assert (job.status, job.attempts) == ("failed", 3)
    assert dead_letters(queues) == [{"job_id": str(job.id), "error": "ProviderError: Timeout", "attempts": 3}]
    assert client.get(f"/api/assets/{photo}", headers=auth(sub)).json()["status"] == "processing_failed"


def test_not_yet_due_message_is_hidden_until_retry_time(client: TestClient) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    photo = upload_without_processing(client, sub, lib, jpeg_bytes())
    job = job_for(photo)
    with get_sessionmaker()() as db:
        stored = db.get(Job, job.id)
        assert stored is not None
        stored.next_attempt_at = datetime.now(UTC) + timedelta(minutes=2)
        db.commit()
    worker = RUNNER.worker()
    message = get_queue_client().receive("analysis", wait_seconds=0)[0]
    assert worker.handle("analysis", message) == "not_due"
    assert job_for(photo).attempts == 0


# --- recovery ------------------------------------------------------------------------------


def test_crashed_workers_job_is_picked_up_after_its_claim_expires(client: TestClient) -> None:
    RUNNER.provider = FakeProvider()
    sub = new_sub()
    lib = personal_library(client, sub)
    photo = upload_without_processing(client, sub, lib, jpeg_bytes())
    job = job_for(photo)

    crashed = RUNNER.worker(worker_id="crashed")
    assert crashed._claim(job.id)  # claimed, then the container died

    # Another worker sees the claim is still fresh and leaves the job alone...
    message = get_queue_client().receive("analysis", wait_seconds=0)[0]
    assert RUNNER.worker(worker_id="b").handle("analysis", message) == "busy"

    # ...but once the 5-minute claim has expired, it takes over and finishes.
    later = RUNNER.worker(worker_id="c", now=lambda: datetime.now(UTC) + timedelta(minutes=6))
    get_queue_client().send("analysis", {"job_id": str(job.id)})
    RUNNER.run(later)
    finished = job_for(photo)
    assert (finished.status, finished.attempts) == ("completed", 2)


def test_heartbeat_extends_only_its_own_claim(client: TestClient) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    photo = upload_without_processing(client, sub, lib, jpeg_bytes())
    job = job_for(photo)
    worker = RUNNER.worker(worker_id="a")
    assert worker._claim(job.id)
    first = job_for(photo).lease_expires_at
    message = get_queue_client().receive("analysis", wait_seconds=0)[0]

    RUNNER.worker(worker_id="intruder", now=lambda: datetime.now(UTC) + timedelta(hours=1)).renew(
        "analysis", message["ReceiptHandle"], job.id
    )
    assert job_for(photo).lease_expires_at == first

    RUNNER.worker(worker_id="a", now=lambda: datetime.now(UTC) + timedelta(minutes=3)).renew(
        "analysis", message["ReceiptHandle"], job.id
    )
    renewed = job_for(photo).lease_expires_at
    assert first is not None and renewed is not None and renewed > first


def test_graceful_shutdown_finishes_current_job(client: TestClient) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    photo = upload_without_processing(client, sub, lib, jpeg_bytes())
    upload_without_processing(client, sub, lib, jpeg_bytes("blue"))  # a second job waits in the queue

    # The deploy sends SIGTERM while the first photo is being analyzed.
    RUNNER.provider = FakeProvider(on_call=lambda: os.kill(os.getpid(), signal.SIGTERM))
    worker = RUNNER.worker()
    previous = signal.getsignal(signal.SIGTERM), signal.getsignal(signal.SIGINT)
    try:
        worker.run()  # returns instead of polling forever
    finally:
        signal.signal(signal.SIGTERM, previous[0])
        signal.signal(signal.SIGINT, previous[1])
    statuses = sorted(j.status for j in _all_jobs())
    assert statuses == ["completed", "queued"]  # current job finished; the next one was left for later
    assert job_for(photo).status in ("completed", "queued")


def _all_jobs() -> list[Job]:
    with get_sessionmaker()() as db:
        return list(db.scalars(select(Job)).all())


def test_trashing_a_photo_cancels_its_waiting_job(client: TestClient) -> None:
    provider = FakeProvider()
    RUNNER.provider = provider
    sub = new_sub()
    lib = personal_library(client, sub)
    photo = upload_without_processing(client, sub, lib, jpeg_bytes())
    client.post(f"/api/assets/{photo}/trash", headers=auth(sub))
    RUNNER.run()
    assert job_for(photo).status == "cancelled"
    assert provider.calls == 0


def test_retry_button_does_not_queue_twice(client: TestClient) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    photo = upload_without_processing(client, sub, lib, jpeg_bytes())
    first = client.post(f"/api/assets/{photo}/reanalyze", headers=auth(sub)).json()
    assert first["job"]["id"] == str(job_for(photo).id)
    assert len(_all_jobs()) == 1


def test_malformed_message_is_dropped() -> None:
    get_queue_client().send("analysis", {"nonsense": True})
    message = get_queue_client().receive("analysis", wait_seconds=0)[0]
    assert RUNNER.worker().handle("analysis", message) == "malformed"
    assert get_queue_client().receive("analysis", wait_seconds=0) == []


def test_cleanup_job_expires_old_uploads(client: TestClient, s3: Any) -> None:
    from worker.__main__ import main

    sub = new_sub()
    lib = personal_library(client, sub)
    body = start_upload(client, sub, lib, jpeg_bytes()).json()
    with get_sessionmaker()() as db:
        session = db.get(UploadSession, uuid.UUID(body["upload_id"]))
        assert session is not None
        session.expires_at = datetime.now(UTC) - timedelta(hours=1)
        db.commit()
    assert main(["worker", "cleanup"]) == 0
    RUNNER.run()
    assert client.get(f"/api/uploads/{body['upload_id']}", headers=auth(sub)).json()["status"] == "expired"
    assert s3.list_multipart_uploads(Bucket="pictoharbor-test").get("Uploads", []) == []


# --- job status for people and admins --------------------------------------------------


def test_admin_summary_is_admin_only(client: TestClient, settings: Any, monkeypatch: Any) -> None:
    monkeypatch.setattr(settings, "job_retry_delays_seconds", "0,0")
    RUNNER.provider = FakeProvider(fail_times=99)
    sub = new_sub()
    lib = personal_library(client, sub)
    upload(client, sub, lib, jpeg_bytes())
    assert client.get("/api/admin/jobs", headers=auth(sub)).status_code == 403
    admin = new_sub()
    summary = client.get("/api/admin/jobs", headers=auth(admin, groups=["pictoharbor-admins"])).json()
    assert summary["counts"]["failed"] == 1
    assert summary["dead_letter_messages"]["analysis"] == 1
    assert summary["outbox_unsent"] == 0
    assert summary["recent_failures"][0]["error"] == "ProviderError: Timeout"


def test_other_people_cannot_see_or_retry_my_jobs(client: TestClient) -> None:
    alice, bob = new_sub(), new_sub()
    lib = personal_library(client, alice)
    personal_library(client, bob)
    photo = upload_without_processing(client, alice, lib, jpeg_bytes())
    assert client.get(f"/api/assets/{photo}", headers=auth(bob)).status_code == 404
    assert client.post(f"/api/assets/{photo}/reanalyze", headers=auth(bob)).status_code == 404


# --- queue rules and permissions --------------------------------------------------------


def test_queues_have_dead_letter_queues_and_encryption(queues: Any) -> None:
    url = queues.get_queue_url(QueueName="pictoharbor-test-analysis")["QueueUrl"]
    attrs = queues.get_queue_attributes(QueueUrl=url, AttributeNames=["All"])["Attributes"]
    redrive = json.loads(attrs["RedrivePolicy"])
    assert redrive["deadLetterTargetArn"].endswith("pictoharbor-test-analysis-dlq")
    assert int(redrive["maxReceiveCount"]) == MAX_RECEIVE_COUNT > 3  # above the app's 3 attempts
    assert attrs["VisibilityTimeout"] == "300"
    assert attrs["ReceiveMessageWaitTimeSeconds"] == "20"
    assert attrs["SqsManagedSseEnabled"] == "true"
    dlq = queues.get_queue_url(QueueName="pictoharbor-test-analysis-dlq")["QueueUrl"]
    dlq_attrs = queues.get_queue_attributes(QueueUrl=dlq, AttributeNames=["MessageRetentionPeriod"])["Attributes"]
    assert dlq_attrs["MessageRetentionPeriod"] == str(14 * 24 * 3600)


def test_worker_policy_is_least_privilege() -> None:
    policy = worker_access_policy("us-west-2", "123456789012", "pictoharbor-prod", "us.amazon.nova-lite-v1:0")
    actions = {a for s in policy["Statement"] for a in s["Action"]}
    assert not any(a.endswith("*") for a in actions)
    assert {"sqs:DeleteQueue", "sqs:PurgeQueue", "sqs:SetQueueAttributes"}.isdisjoint(actions)
    assert {a for a in actions if a.startswith("bedrock:")} == {"bedrock:InvokeModel"}
    assert policy["Statement"][0]["Resource"] == "arn:aws:sqs:us-west-2:123456789012:pictoharbor-prod-*"


# --- Amazon Bedrock (Nova Lite) ---------------------------------------------------------


def _bedrock() -> Any:
    return boto3.client("bedrock-runtime", region_name="us-west-2", aws_access_key_id="x", aws_secret_access_key="x")


def test_bedrock_request_and_response_format() -> None:
    client = _bedrock()
    stub = Stubber(client)
    payload = {
        "description": "A red car.",
        "category": "Vehicles & Motorsports",
        "subject": "Red Car",
        "tags": ["car", "Red"],
        "visible_text": "",
        "confidence": 91,
    }
    text = f"Here you go:\n```json\n{json.dumps(payload)}\n```"  # models sometimes add words or fences
    stub.add_response(
        "converse",
        {
            "output": {"message": {"role": "assistant", "content": [{"text": text}]}},
            "stopReason": "end_turn",
            "usage": {"inputTokens": 1, "outputTokens": 1, "totalTokens": 2},
            "metrics": {"latencyMs": 1},
        },
        {
            "modelId": "us.amazon.nova-lite-v1:0",
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"image": {"format": "webp", "source": {"bytes": b"RIFFdata"}}},
                        {"text": __import__("app.services.ai", fromlist=["PROMPT"]).PROMPT},
                    ],
                }
            ],
            "inferenceConfig": {"maxTokens": 500, "temperature": 0},
        },
    )
    with stub:
        result = BedrockProvider("us.amazon.nova-lite-v1:0", client).analyze(b"RIFFdata", "image/webp")
    assert result.category == "Cars & vehicles"  # old names map to the new categories
    assert result.tags == ["car", "red"]
    assert result.confidence == 91


def test_bedrock_errors_keep_only_the_error_type() -> None:
    client = _bedrock()
    stub = Stubber(client)
    stub.add_client_error("converse", service_error_code="ThrottlingException", service_message="secret detail")
    with stub, pytest.raises(ProviderError) as caught:
        BedrockProvider("m", client).analyze(b"x", "image/webp")
    assert str(caught.value) == "ThrottlingException"  # the type only
    assert "secret detail" not in str(caught.value)
    with pytest.raises(ProviderError):
        BedrockProvider("m", client).analyze(b"x", "image/tiff")


def test_sqs_endpoint_is_the_emulator() -> None:
    assert get_queue_client()._sqs.meta.endpoint_url == S3_ENDPOINT


def test_normalize_category_handles_new_old_and_unknown_names() -> None:
    from app.services.ai import normalize_category

    assert normalize_category("Dogs") == "Dogs"
    assert normalize_category("  cats ") == "Cats"
    assert normalize_category("Screenshots") == "Documents & screenshots"
    assert normalize_category("Architecture") == "Places & travel"
    assert normalize_category("Spaceships") == "Everything else"
    assert normalize_category(None) == "Everything else"
