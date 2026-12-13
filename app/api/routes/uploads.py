import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel, Field

from app.auth.deps import DB, CurrentUser
from app.core.config import get_settings
from app.db.session import get_sessionmaker
from app.services import access
from app.services import assets as catalog
from app.services import uploads as svc
from app.services.jobs import publish_pending
from app.services.queues import get_queue_client
from app.services.storage import get_storage

router = APIRouter(prefix="/api", tags=["uploads"])

Checksum = Annotated[str, Field(min_length=44, max_length=44)]


class StartUpload(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    size: int = Field(gt=0)
    sha256: str = Field(min_length=64, max_length=64)
    part_checksums: list[Checksum] = Field(min_length=1, max_length=svc.MAX_PARTS)


class PartLink(BaseModel):
    part_number: int
    url: str
    headers: dict[str, str]


class UploadStarted(BaseModel):
    duplicate: bool
    asset_id: uuid.UUID | None = None
    upload_id: uuid.UUID | None = None
    part_size: int | None = None
    expires_at: datetime | None = None
    parts: list[PartLink] = []


@router.get("/uploads/config")
def upload_config(user: CurrentUser) -> dict[str, int]:
    settings = get_settings()
    return {"part_size": settings.upload_part_size, "max_bytes": settings.max_upload_bytes}


@router.post("/libraries/{library_id}/uploads", response_model=UploadStarted)
def start(library_id: uuid.UUID, body: StartUpload, db: DB, user: CurrentUser) -> UploadStarted:
    lib = access.get_library(db, user, library_id)
    result = svc.start_upload(
        db,
        get_storage(),
        get_settings(),
        user,
        lib,
        filename=body.filename,
        size=body.size,
        sha256=body.sha256,
        part_checksums=body.part_checksums,
    )
    if result.duplicate_of is not None:
        return UploadStarted(duplicate=True, asset_id=result.duplicate_of)
    session = result.session
    if session is None:  # pragma: no cover - start_upload always returns one or the other
        raise HTTPException(500, "Upload could not be started.")
    return UploadStarted(
        duplicate=False,
        upload_id=session.id,
        asset_id=session.asset_id,
        part_size=session.part_size,
        expires_at=session.expires_at,
        parts=[PartLink(**p) for p in result.parts],
    )


@router.get("/uploads/{upload_id}")
def upload_status(upload_id: uuid.UUID, db: DB, user: CurrentUser) -> dict[str, object]:
    session = svc.get_session(db, user, upload_id)
    return {
        "status": session.status,
        "part_count": session.part_count,
        "uploaded_parts": svc.uploaded_parts(db, get_storage(), session),
        "expires_at": session.expires_at.isoformat(),
        "error": session.error,
    }


class PartsRequest(BaseModel):
    part_numbers: list[int] = Field(min_length=1, max_length=svc.MAX_PARTS)


@router.post("/uploads/{upload_id}/parts")
def new_links(upload_id: uuid.UUID, body: PartsRequest, db: DB, user: CurrentUser) -> dict[str, list[PartLink]]:
    session = svc.get_session(db, user, upload_id)
    links = svc.refresh_links(db, get_storage(), get_settings(), session, body.part_numbers)
    return {"parts": [PartLink(**p) for p in links]}


@router.post("/uploads/{upload_id}/complete")
def complete(upload_id: uuid.UUID, background: BackgroundTasks, db: DB, user: CurrentUser) -> dict[str, object]:
    storage = get_storage()
    session = svc.get_session(db, user, upload_id)
    asset, duplicate = svc.complete_upload(db, storage, user, session)
    if not duplicate:
        # Send the new job to SQS right away; the outbox sweep retries if SQS is unavailable.
        background.add_task(publish_pending, get_sessionmaker(), get_queue_client())
    return {
        "duplicate": duplicate,
        "asset": catalog.serialize(db, user, asset, storage, get_settings().view_url_ttl_seconds),
    }


@router.delete("/uploads/{upload_id}", status_code=204)
def cancel(upload_id: uuid.UUID, db: DB, user: CurrentUser) -> None:
    session = svc.get_session(db, user, upload_id)
    svc.abort_upload(db, get_storage(), user, session)
