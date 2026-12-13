"""Background jobs and the transactional outbox.

`enqueue` adds a job and its outbox entry to the caller's database transaction, so
they are saved together with the photo (or not at all). `publish_pending` then sends
outbox entries to SQS. It runs right after the request and on a timer in the API, so
an SQS outage only delays work; it never loses it. `recover_stuck` covers the rarer case
of a message lost after it was sent (for example a self-hosted queue restarted before saving it).
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, exists, func, or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.models import Job, OutboxEvent
from app.services.queues import QueueClient

log = logging.getLogger(__name__)

QUEUE_FOR_KIND = {"process_asset": "analysis", "nas_ingest": "ingest", "cleanup_uploads": "maintenance"}
ACTIVE = ("queued", "processing")


def enqueue(
    db: Session,
    kind: str,
    *,
    asset_id: uuid.UUID | None = None,
    library_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    options: dict[str, Any] | None = None,
) -> Job:
    queue = QUEUE_FOR_KIND[kind]
    job = Job(
        id=uuid.uuid4(),
        kind=kind,
        queue=queue,
        asset_id=asset_id,
        library_id=library_id,
        created_by=user_id,
        options=options or {},
        status="queued",
        max_attempts=get_settings().job_max_attempts,
    )
    db.add(job)
    db.flush()
    db.add(OutboxEvent(job_id=job.id, queue=queue, payload={"job_id": str(job.id)}))
    return job


def publish_pending(sessions: sessionmaker[Session], queues: QueueClient, *, limit: int = 100) -> int:
    """Send unsent outbox entries to SQS. Safe to run from several processes at once."""
    sent = 0
    with sessions() as db:
        rows = db.scalars(
            select(OutboxEvent)
            .where(OutboxEvent.published_at.is_(None))
            .order_by(OutboxEvent.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        ).all()
        for row in rows:
            try:
                queues.send(row.queue, row.payload)
            except Exception as exc:  # noqa: BLE001 - any SQS/network failure: keep the row and retry later
                row.attempts += 1
                row.last_error = type(exc).__name__
                log.warning("Outbox publish failed for job %s: %s", row.job_id, type(exc).__name__)
                break  # SQS is probably down; stop and try again on the next sweep
            row.published_at = datetime.now(UTC)
            row.attempts += 1
            sent += 1
        db.commit()
    return sent


def recover_stuck(
    sessions: sessionmaker[Session], queues: QueueClient, *, stale_seconds: int, now: datetime | None = None
) -> int:
    """Re-send messages for jobs that have waited too long while their queue is empty.

    A queue holding no messages at all (none waiting, in progress or hidden for a retry) while
    a job is still due means that job's message was lost. Sending it again is safe: a worker
    claims each job in PostgreSQL, so a duplicate is dropped. Returns the number re-queued.
    """
    now = now or datetime.now(UTC)
    cutoff = now - timedelta(seconds=stale_seconds)
    recovered = 0
    for queue in sorted(set(QUEUE_FOR_KIND.values())):
        try:
            if queues.total_depth(queue) > 0:
                continue  # messages are still flowing; nothing is lost
        except Exception as exc:  # noqa: BLE001 - queue unreachable: try again next time
            log.warning("Recovery check skipped for %s: %s", queue, type(exc).__name__)
            continue
        with sessions() as db:
            recent_or_unsent = exists().where(
                OutboxEvent.job_id == Job.id,
                or_(OutboxEvent.published_at.is_(None), OutboxEvent.created_at >= cutoff),
            )
            stuck = db.scalars(
                select(Job)
                .where(
                    Job.queue == queue,
                    or_(
                        and_(Job.status == "queued", func.coalesce(Job.next_attempt_at, Job.created_at) < cutoff),
                        and_(Job.status == "processing", Job.lease_expires_at < cutoff),
                    ),
                    ~recent_or_unsent,
                )
                .limit(500)
                .with_for_update(skip_locked=True)
            ).all()
            for job in stuck:
                db.add(OutboxEvent(job_id=job.id, queue=queue, payload={"job_id": str(job.id)}))
                log.warning("Re-queued job %s (no message in %s for %ss)", job.id, queue, stale_seconds)
            db.commit()
            recovered += len(stuck)
    return recovered


def cancel_for_asset(db: Session, asset_id: uuid.UUID) -> None:
    db.execute(
        update(Job)
        .where(Job.asset_id == asset_id, Job.status == "queued")
        .values(status="cancelled", finished_at=datetime.now(UTC))
    )


def latest_for_asset(db: Session, asset_id: uuid.UUID) -> Job | None:
    return db.scalar(
        select(Job)
        .where(Job.asset_id == asset_id, Job.kind == "process_asset")
        .order_by(Job.created_at.desc())
        .limit(1)
    )


def job_view(job: Job | None) -> dict[str, Any] | None:
    if job is None:
        return None
    return {
        "id": str(job.id),
        "status": job.status,
        "attempts": job.attempts,
        "max_attempts": job.max_attempts,
        "error": job.last_error if job.status == "failed" else None,
    }


def summary(db: Session, queues: QueueClient | None) -> dict[str, Any]:
    counts: dict[str, int] = {
        row[0]: row[1] for row in db.execute(select(Job.status, func.count()).group_by(Job.status))
    }
    oldest = db.scalar(select(func.min(Job.created_at)).where(Job.status == "queued"))
    unsent = db.scalar(select(func.count()).select_from(OutboxEvent).where(OutboxEvent.published_at.is_(None))) or 0
    dead_letters: dict[str, int | None] = {}
    for queue in QUEUE_FOR_KIND.values():
        try:
            dead_letters[queue] = queues.depth(queue, dead_letter=True) if queues else None
        except Exception:  # noqa: BLE001 - summary is best effort
            dead_letters[queue] = None
    recent_failures = db.scalars(
        select(Job).where(Job.status == "failed").order_by(Job.finished_at.desc().nulls_last()).limit(10)
    ).all()
    return {
        "counts": {
            status: counts.get(status, 0) for status in ("queued", "processing", "completed", "failed", "cancelled")
        },
        "oldest_queued_seconds": int((datetime.now(UTC) - oldest).total_seconds()) if oldest else None,
        "outbox_unsent": unsent,
        "dead_letter_messages": dead_letters,
        "recent_failures": [
            {"job_id": str(j.id), "asset_id": str(j.asset_id) if j.asset_id else None, "error": j.last_error}
            for j in recent_failures
        ],
    }


def retry_delay(attempt: int) -> timedelta:
    """Delay before the next attempt, after `attempt` attempts have failed."""
    delays = get_settings().retry_delays or [30]
    return timedelta(seconds=delays[min(attempt, len(delays)) - 1])
