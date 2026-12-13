"""PictoHarbor background worker (runs as its own ECS Fargate service).

For each SQS message:
1. Claim the job in PostgreSQL. Only one worker can hold a job; a claim (lease) lasts
   5 minutes and is renewed every minute while work continues.
2. Do the work. Results and "completed" are saved in one transaction.
3. Delete the message only after that transaction commits.

On failure the job is retried after the configured delays (30 s, then 2 min). After the
last attempt the job is marked failed, the photo shows "Processing failed" with a Retry
button, and a copy of the message goes to the queue's dead-letter queue (kept 14 days).
A duplicate or late message for a finished job is simply dropped.
"""

import json
import logging
import os
import signal
import socket
import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.db.models import Asset, Job, UploadSession
from app.services.ai import AIProvider
from app.services.analysis import process_asset
from app.services.jobs import retry_delay
from app.services.queues import QueueClient
from app.services.storage import S3Storage

log = logging.getLogger("pictoharbor.worker")

Handler = Callable[[Session, Job], str]


class Worker:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        queues: QueueClient,
        storage: S3Storage,
        provider: AIProvider | None,
        settings: Settings,
        *,
        poll: tuple[str, ...] = ("analysis", "maintenance"),
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        worker_id: str | None = None,
    ) -> None:
        self.sessions = sessions
        self.queues = queues
        self.storage = storage
        self.provider = provider
        self.settings = settings
        self.poll = poll
        self.now = now
        self.worker_id = worker_id or f"{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:6]}"
        self.stopping = threading.Event()
        self.handlers: dict[str, Handler] = {
            "process_asset": lambda db, job: process_asset(db, self.storage, self.provider, job),
            "cleanup_uploads": self._cleanup_uploads,
        }

    # --- main loop ---------------------------------------------------------------------------

    def run(self) -> None:
        signal.signal(signal.SIGTERM, lambda *_: self.stop())
        signal.signal(signal.SIGINT, lambda *_: self.stop())
        log.info("worker %s started; polling %s", self.worker_id, ", ".join(self.poll))
        while not self.stopping.is_set():
            self.poll_once(wait_seconds=20)
        log.info("worker %s stopped cleanly", self.worker_id)

    def stop(self) -> None:
        """Stop taking new messages; the job in progress is allowed to finish."""
        self.stopping.set()

    def poll_once(self, *, wait_seconds: int) -> int:
        handled = 0
        for i, queue in enumerate(self.poll):
            if self.stopping.is_set():
                break
            # Long-poll the main queue; just peek at the others.
            for message in self.queues.receive(queue, wait_seconds=wait_seconds if i == 0 else 0):
                self.handle(queue, message)
                handled += 1
        return handled

    # --- one message -------------------------------------------------------------------------

    def handle(self, queue: str, message: dict[str, Any]) -> str:
        receipt = message["ReceiptHandle"]
        try:
            job_id = uuid.UUID(json.loads(message["Body"])["job_id"])
        except (ValueError, KeyError, TypeError):
            log.error("dropping malformed message on %s", queue)
            self.queues.delete(queue, receipt)
            return "malformed"

        if not self._claim(job_id):
            return self._not_claimed(queue, receipt, job_id)

        heartbeat = threading.Thread(target=self._heartbeat, args=(queue, receipt, job_id), daemon=True)
        done = threading.Event()
        self._done = done
        heartbeat.start()
        try:
            with self.sessions() as db:
                job = db.get(Job, job_id)
                if job is None:
                    raise LookupError("job vanished")
                outcome = self.handlers[job.kind](db, job)
                job.status = "cancelled" if outcome == "cancelled" else "completed"
                job.finished_at = self.now()
                job.last_error = None
                job.lease_owner = None
                job.lease_expires_at = None
                db.commit()
            self.queues.delete(queue, receipt)  # only after the results are safely saved
            log.info("job %s %s (%s)", job_id, outcome, queue)
            return outcome
        except Exception as exc:  # noqa: BLE001 - every failure is recorded and retried
            return self._failed(queue, receipt, job_id, exc)
        finally:
            done.set()
            heartbeat.join(timeout=5)

    def _claim(self, job_id: uuid.UUID) -> bool:
        now = self.now()
        lease_until = now + timedelta(seconds=self.settings.job_lease_seconds)
        with self.sessions() as db:
            claimed = db.execute(
                update(Job)
                .where(
                    Job.id == job_id,
                    or_(
                        (Job.status == "queued") & or_(Job.next_attempt_at.is_(None), Job.next_attempt_at <= now),
                        (Job.status == "processing") & (Job.lease_expires_at < now),  # a crashed worker's job
                    ),
                )
                .values(
                    status="processing",
                    attempts=Job.attempts + 1,
                    lease_owner=self.worker_id,
                    lease_expires_at=lease_until,
                    started_at=now,
                )
                .returning(Job.id)
            ).first()
            db.commit()
        return claimed is not None

    def _not_claimed(self, queue: str, receipt: str, job_id: uuid.UUID) -> str:
        with self.sessions() as db:
            job = db.get(Job, job_id)
        now = self.now()
        if job is None or job.status in ("completed", "failed", "cancelled"):
            self.queues.delete(queue, receipt)  # duplicate or late delivery: nothing to do
            return "duplicate"
        wake_at = job.lease_expires_at if job.status == "processing" else job.next_attempt_at
        seconds = int((wake_at - now).total_seconds()) + 1 if wake_at else 30
        self.queues.hide(queue, receipt, max(seconds, 1))
        return "busy" if job.status == "processing" else "not_due"

    def _heartbeat(self, queue: str, receipt: str, job_id: uuid.UUID) -> None:
        while not self._done.wait(self.settings.job_heartbeat_seconds):
            self.renew(queue, receipt, job_id)

    def renew(self, queue: str, receipt: str, job_id: uuid.UUID) -> None:
        """Extend the job claim and keep the SQS message hidden while work continues."""
        lease = self.settings.job_lease_seconds
        with self.sessions() as db:
            db.execute(
                update(Job)
                .where(Job.id == job_id, Job.lease_owner == self.worker_id, Job.status == "processing")
                .values(lease_expires_at=self.now() + timedelta(seconds=lease))
            )
            db.commit()
        try:
            self.queues.hide(queue, receipt, lease)
        except Exception:  # noqa: BLE001 - the lease in PostgreSQL still protects the job
            log.warning("could not extend message visibility for job %s", job_id)

    def _failed(self, queue: str, receipt: str, job_id: uuid.UUID, exc: Exception) -> str:
        # Keep only the error type and a short message: never image data or secrets.
        error = f"{type(exc).__name__}: {str(exc)[:200]}".strip().rstrip(":")
        with self.sessions() as db:
            job = db.get(Job, job_id)
            if job is None:
                self.queues.delete(queue, receipt)
                return "missing"
            job.last_error = error[:300]
            job.lease_owner = None
            job.lease_expires_at = None
            if job.attempts < job.max_attempts:
                delay = retry_delay(job.attempts)
                job.status = "queued"
                job.next_attempt_at = self.now() + delay
                db.commit()
                self.queues.hide(queue, receipt, int(delay.total_seconds()))
                log.warning("job %s attempt %s failed (%s); retrying in %s", job_id, job.attempts, error, delay)
                return "retrying"
            job.status = "failed"
            job.finished_at = self.now()
            if job.asset_id:
                asset = db.get(Asset, job.asset_id)
                if asset is not None and asset.trashed_at is None:
                    asset.status = "processing_failed"
            attempts = job.attempts
            db.commit()
        self.queues.send(queue, {"job_id": str(job_id), "error": error[:300], "attempts": attempts}, dead_letter=True)
        self.queues.delete(queue, receipt)
        log.error("job %s failed after %s attempts: %s", job_id, attempts, error)
        return "failed"

    # --- maintenance -------------------------------------------------------------------------

    def _cleanup_uploads(self, db: Session, job: Job) -> str:
        """Mark expired uploads and abort their unfinished S3 multipart uploads."""
        expired = db.scalars(
            select(UploadSession).where(UploadSession.status == "uploading", UploadSession.expires_at <= self.now())
        ).all()
        for session in expired:
            try:
                self.storage.abort_multipart(session.s3_key, session.s3_upload_id)
            except Exception:  # noqa: BLE001 - S3's 3-day lifecycle rule cleans up anything missed
                log.warning("could not abort upload %s", session.id)
            session.status = "expired"
        return f"expired {len(expired)} upload(s)"
