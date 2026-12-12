import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.auth.deps import DB, CurrentUser
from app.core.config import get_settings
from app.db.models import Category, Collection
from app.db.session import get_sessionmaker
from app.services import access
from app.services import assets as svc
from app.services.ai import get_provider
from app.services.analysis import analyze_asset
from app.services.storage import get_storage

router = APIRouter(prefix="/api", tags=["libraries"])


@router.get("/libraries")
def libraries(db: DB, user: CurrentUser) -> list[dict[str, str]]:
    return [
        {"id": str(a.library.id), "name": a.library.name, "kind": a.library.kind, "role": a.role}
        for a in access.list_libraries(db, user)
    ]


@router.get("/categories")
def categories(db: DB, user: CurrentUser) -> list[str]:
    return list(db.scalars(select(Category.name).order_by(Category.name)).all())


@router.get("/libraries/{library_id}/assets")
def list_assets(
    library_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    status: str | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    category: str | None = None,
    collection_id: uuid.UUID | None = None,
    trashed: bool = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 60,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[dict[str, object]]:
    lib = access.get_library(db, user, library_id)
    if collection_id is not None:
        col = db.get(Collection, collection_id)
        if col is None or col.library_id != library_id:
            raise access.NOT_FOUND
    items = svc.list_assets(
        db,
        user,
        lib,
        status=status,
        q=q,
        category=category,
        collection_id=collection_id,
        trashed=trashed,
        limit=limit,
        offset=offset,
    )
    return [svc.serialize(db, user, a) for a in items]


@router.post("/libraries/{library_id}/assets")
async def upload(
    library_id: uuid.UUID,
    background: BackgroundTasks,
    db: DB,
    user: CurrentUser,
    files: list[UploadFile] = File(...),
) -> dict[str, object]:
    settings = get_settings()
    lib = access.get_library(db, user, library_id)
    if len(files) > settings.max_files_per_batch:
        raise HTTPException(400, f"Maximum {settings.max_files_per_batch} photos per batch.")
    storage = get_storage()
    results = []
    for upload_file in files:
        data = await upload_file.read(settings.max_upload_bytes + 1)
        outcome = svc.store_upload(
            db, storage, user, lib, upload_file.filename or "", data, max_bytes=settings.max_upload_bytes
        )
        results.append(
            {
                "filename": outcome.filename,
                "id": str(outcome.asset_id) if outcome.asset_id else None,
                "duplicate": outcome.duplicate,
                "rejected": outcome.rejected_reason,
            }
        )
        if outcome.asset_id and not outcome.duplicate:
            # Development only: replaced by SQS workers in Phase 4.
            background.add_task(analyze_asset, outcome.asset_id, get_sessionmaker(), storage, get_provider(settings))
    accepted = sum(1 for r in results if r["id"] and not r["duplicate"])
    return {"accepted": accepted, "items": results}


@router.get("/libraries/{library_id}/stats")
def stats(library_id: uuid.UUID, db: DB, user: CurrentUser) -> dict[str, int]:
    return svc.library_stats(db, access.get_library(db, user, library_id))


@router.post("/libraries/{library_id}/trash/empty")
def empty_trash(library_id: uuid.UUID, db: DB, user: CurrentUser) -> dict[str, int]:
    lib = access.get_library(db, user, library_id)
    count, freed = svc.empty_trash(db, get_storage(), user, lib)
    return {"deleted": count, "bytes_freed": freed}


@router.get("/libraries/{library_id}/collections")
def collections(library_id: uuid.UUID, db: DB, user: CurrentUser) -> list[dict[str, str]]:
    access.get_library(db, user, library_id)
    rows = db.scalars(select(Collection).where(Collection.library_id == library_id).order_by(Collection.name)).all()
    return [{"id": str(c.id), "name": c.name} for c in rows]


class NewCollection(BaseModel):
    name: str = Field(min_length=1, max_length=120)


@router.post("/libraries/{library_id}/collections", status_code=201)
def create_collection(library_id: uuid.UUID, body: NewCollection, db: DB, user: CurrentUser) -> dict[str, str]:
    access.get_library(db, user, library_id)
    col = svc.get_or_create_collection(db, user, library_id, body.name)
    db.commit()
    return {"id": str(col.id), "name": col.name}


@router.delete("/libraries/{library_id}/shares/{asset_id}", status_code=204)
def unshare(library_id: uuid.UUID, asset_id: uuid.UUID, db: DB, user: CurrentUser) -> None:
    lib = access.get_library(db, user, library_id)
    asset = access.get_visible_asset(db, user, asset_id)
    svc.unshare(db, user, asset, lib)
