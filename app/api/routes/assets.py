import uuid
from typing import Literal

from fastapi import APIRouter, BackgroundTasks
from pydantic import BaseModel, Field
from sqlalchemy.dialects.postgresql import insert

from app.auth.deps import DB, CurrentUser
from app.core.config import get_settings
from app.db.models import Collection, CollectionAsset, LibraryShare
from app.db.session import get_sessionmaker
from app.services import access, jobs
from app.services import assets as svc
from app.services.queues import get_queue_client
from app.services.storage import get_storage

router = APIRouter(prefix="/api/assets", tags=["assets"])


@router.get("/{asset_id}")
def get_asset(asset_id: uuid.UUID, db: DB, user: CurrentUser) -> dict[str, object]:
    asset = access.get_visible_asset(db, user, asset_id, include_trashed=True)
    return svc.serialize(db, user, asset, get_storage(), get_settings().view_url_ttl_seconds)


@router.get("/{asset_id}/original")
def original(asset_id: uuid.UUID, db: DB, user: CurrentUser) -> dict[str, object]:
    """A 5-minute download link for the untouched original file."""
    asset = access.get_visible_asset(db, user, asset_id, include_trashed=True)
    ttl = get_settings().view_url_ttl_seconds
    url = get_storage().presign_get(asset.storage_key, ttl, download_name=asset.display_filename)
    return {"url": url, "expires_in": ttl}


class Decision(BaseModel):
    action: Literal["approve", "reject"]
    filename: str | None = Field(default=None, max_length=255)
    collection: str | None = Field(default=None, max_length=120)


@router.post("/{asset_id}/decision")
def decision(asset_id: uuid.UUID, body: Decision, db: DB, user: CurrentUser) -> dict[str, object]:
    asset = access.get_modifiable_asset(db, user, asset_id)
    svc.decide(db, user, asset, body.action, body.filename, body.collection)
    return svc.serialize(db, user, asset, get_storage(), get_settings().view_url_ttl_seconds)


class Label(BaseModel):
    """Fields left out (or null) stay as they are. An empty location clears it."""

    name: str | None = Field(default=None, max_length=255)
    location: str | None = Field(default=None, max_length=200)
    album: str | None = Field(default=None, max_length=120)
    tags: list[str] | None = Field(default=None, max_length=50)


@router.patch("/{asset_id}")
def label(asset_id: uuid.UUID, body: Label, db: DB, user: CurrentUser) -> dict[str, object]:
    """Caption This: rename a photo, set where it was taken, file it in an album, and set its tags."""
    asset = access.get_modifiable_asset(db, user, asset_id)
    svc.label(db, user, asset, name=body.name, location=body.location, album=body.album, tags=body.tags)
    return svc.serialize(db, user, asset, get_storage(), get_settings().view_url_ttl_seconds)


@router.post("/{asset_id}/reanalyze", status_code=202)
def reanalyze(asset_id: uuid.UUID, background: BackgroundTasks, db: DB, user: CurrentUser) -> dict[str, object]:
    """Process the photo again (the Retry button). Also used after AI is switched on."""
    asset = access.get_modifiable_asset(db, user, asset_id)
    latest = jobs.latest_for_asset(db, asset.id)
    if latest is not None and latest.status in jobs.ACTIVE:
        return {"queued": True, "job": jobs.job_view(latest)}  # already waiting or running
    asset.status = "queued"
    job = jobs.enqueue(db, "process_asset", asset_id=asset.id, library_id=asset.library_id, user_id=user.id)
    db.commit()
    background.add_task(jobs.publish_pending, get_sessionmaker(), get_queue_client())
    return {"queued": True, "job": jobs.job_view(job)}


class ShareRequest(BaseModel):
    library_id: uuid.UUID


@router.post("/{asset_id}/share", status_code=204)
def share(asset_id: uuid.UUID, body: ShareRequest, db: DB, user: CurrentUser) -> None:
    asset = access.get_modifiable_asset(db, user, asset_id)
    target = access.get_library(db, user, body.library_id)
    svc.share(db, user, asset, target)


class CollectionRef(BaseModel):
    collection_id: uuid.UUID


def _collection_for(db: DB, user: CurrentUser, asset_id: uuid.UUID, collection_id: uuid.UUID) -> Collection:
    asset = access.get_visible_asset(db, user, asset_id)
    col = db.get(Collection, collection_id)
    if col is None:
        raise access.NOT_FOUND
    access.get_library(db, user, col.library_id)  # must be a member of the collection's library
    in_library = asset.library_id == col.library_id or db.get(LibraryShare, (col.library_id, asset.id)) is not None
    if not in_library:
        raise access.FORBIDDEN
    return col


@router.post("/{asset_id}/collections", status_code=204)
def add_to_collection(asset_id: uuid.UUID, body: CollectionRef, db: DB, user: CurrentUser) -> None:
    col = _collection_for(db, user, asset_id, body.collection_id)
    db.execute(
        insert(CollectionAsset)
        .values(collection_id=col.id, asset_id=asset_id, added_by=user.id)
        .on_conflict_do_nothing()
    )
    db.commit()


@router.delete("/{asset_id}/collections/{collection_id}", status_code=204)
def remove_from_collection(asset_id: uuid.UUID, collection_id: uuid.UUID, db: DB, user: CurrentUser) -> None:
    col = _collection_for(db, user, asset_id, collection_id)
    link = db.get(CollectionAsset, (col.id, asset_id))
    if link is not None:
        db.delete(link)
        db.commit()


@router.post("/{asset_id}/trash", status_code=204)
def trash(asset_id: uuid.UUID, db: DB, user: CurrentUser) -> None:
    svc.trash(db, user, access.get_modifiable_asset(db, user, asset_id))


@router.post("/{asset_id}/restore", status_code=204)
def restore(asset_id: uuid.UUID, db: DB, user: CurrentUser) -> None:
    svc.restore(db, user, access.get_modifiable_asset(db, user, asset_id, include_trashed=True))


@router.delete("/{asset_id}")
def delete_forever(asset_id: uuid.UUID, db: DB, user: CurrentUser) -> dict[str, int]:
    asset = access.get_modifiable_asset(db, user, asset_id, include_trashed=True)
    return {"bytes_freed": svc.delete_permanently(db, get_storage(), user, asset)}
