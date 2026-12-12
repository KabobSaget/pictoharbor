"""Audit logging. Never pass tokens, image bytes or other secrets in `details`."""

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.db.models import AuditEvent


def record(
    db: Session,
    user_id: uuid.UUID | None,
    action: str,
    *,
    library_id: uuid.UUID | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditEvent(
            user_id=user_id,
            action=action,
            library_id=library_id,
            target_type=target_type,
            target_id=target_id,
            details=details or {},
        )
    )
