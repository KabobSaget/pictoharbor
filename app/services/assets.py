"""Photo catalog operations: upload, listing/search, review, sharing, trash, delete."""

import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import PurePath
from typing import Any

from sqlalchemy import Select, delete, exists, func, or_, select, true
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.models import (
    AIAnalysis,
    Asset,
    AssetMetadata,
    AssetTag,
    Category,
    Collection,
    CollectionAsset,
    FilenameSuggestion,
    Library,
    LibraryMember,
    LibraryShare,
    ReviewAction,
    Tag,
    User,
)
from app.services.access import FORBIDDEN, NOT_FOUND, LibraryAccess, can_modify_asset
from app.services.audit import record
from app.services.media import IMAGE_EXTENSIONS, InvalidImage, inspect_image
from app.services.storage import Storage, original_key

REVIEW_PENDING = ("queued", "ready_for_review", "needs_ai_setup", "analysis_error", "unsupported_format")


@dataclass
class UploadOutcome:
    filename: str
    asset_id: uuid.UUID | None = None
    duplicate: bool = False
    rejected_reason: str | None = None


def clean_filename(name: str | None) -> str:
    base = PurePath((name or "photo.jpg").replace("\\", "/")).name.strip()
    return (base or "photo.jpg")[:255]


def store_upload(
    db: Session,
    storage: Storage,
    user: User,
    access: LibraryAccess,
    filename: str,
    data: bytes,
    *,
    max_bytes: int,
) -> UploadOutcome:
    filename = clean_filename(filename)
    extension = PurePath(filename).suffix.lower()
    if extension not in IMAGE_EXTENSIONS:
        return UploadOutcome(filename, rejected_reason="unsupported file type")
    if not data:
        return UploadOutcome(filename, rejected_reason="empty file")
    if len(data) > max_bytes:
        return UploadOutcome(filename, rejected_reason=f"larger than {max_bytes // (1024 * 1024)} MB")
    try:
        info = inspect_image(data, extension)
    except InvalidImage:
        return UploadOutcome(filename, rejected_reason="not a valid image")

    digest = hashlib.sha256(data).hexdigest()
    existing = db.scalar(select(Asset).where(Asset.library_id == access.library.id, Asset.sha256 == digest))
    if existing is not None:
        return UploadOutcome(filename, asset_id=existing.id, duplicate=True)

    asset_id = uuid.uuid4()
    key = original_key(access.library.id, asset_id, extension)
    storage.put(key, data)
    asset = Asset(
        id=asset_id,
        library_id=access.library.id,
        uploaded_by=user.id,
        original_filename=filename,
        display_filename=filename,
        storage_key=key,
        mime_type=info.mime_type,
        file_size=len(data),
        sha256=digest,
        status="queued",
    )
    asset.asset_metadata = AssetMetadata(
        captured_at=info.captured_at,
        camera_make=info.camera_make,
        camera_model=info.camera_model,
        width=info.width,
        height=info.height,
        exif=info.exif,
    )
    db.add(asset)
    record(db, user.id, "asset.uploaded", library_id=access.library.id, target_type="asset", target_id=str(asset_id))
    db.commit()
    return UploadOutcome(filename, asset_id=asset_id)


def _assets_in_library(library_id: uuid.UUID) -> Select[Asset]:
    shared = exists().where(LibraryShare.asset_id == Asset.id, LibraryShare.library_id == library_id)
    return select(Asset).where(or_(Asset.library_id == library_id, shared))


def list_assets(
    db: Session,
    user: User,
    access: LibraryAccess,
    *,
    status: str | None = None,
    q: str | None = None,
    category: str | None = None,
    collection_id: uuid.UUID | None = None,
    trashed: bool = False,
    limit: int = 60,
    offset: int = 0,
) -> list[Asset]:
    library_id = access.library.id
    if trashed:
        # Trash shows only the user's own deleted photos (all of them, for admins).
        query = select(Asset).where(Asset.library_id == library_id, Asset.trashed_at.is_not(None))
        if not access.is_admin:
            query = query.where(Asset.uploaded_by == user.id)
    else:
        query = _assets_in_library(library_id).where(Asset.trashed_at.is_(None))
    if status:
        query = query.where(Asset.status == status)
    if category:
        query = query.join(Category, Category.id == Asset.category_id).where(Category.name == category)
    if collection_id:
        query = query.where(
            exists().where(CollectionAsset.asset_id == Asset.id, CollectionAsset.collection_id == collection_id)
        )
    if q:
        like = f"%{q.strip()[:100]}%"
        latest = (
            select(AIAnalysis.description, AIAnalysis.visible_text)
            .where(AIAnalysis.asset_id == Asset.id, AIAnalysis.status == "completed")
            .order_by(AIAnalysis.created_at.desc())
            .limit(1)
            .lateral()
        )
        tag_match = exists().where(AssetTag.asset_id == Asset.id, AssetTag.tag_id == Tag.id, Tag.name.ilike(like))
        cat_match = exists().where(Category.id == Asset.category_id, Category.name.ilike(like))
        query = query.outerjoin(latest, true()).where(
            or_(
                Asset.original_filename.ilike(like),
                Asset.display_filename.ilike(like),
                latest.c.description.ilike(like),
                latest.c.visible_text.ilike(like),
                tag_match,
                cat_match,
            )
        )
    query = query.order_by(Asset.created_at.desc(), Asset.id).limit(min(limit, 200)).offset(max(offset, 0))
    return list(db.scalars(query).unique())


def serialize(db: Session, user: User, asset: Asset) -> dict[str, Any]:
    analysis = db.scalar(
        select(AIAnalysis)
        .where(AIAnalysis.asset_id == asset.id, AIAnalysis.status == "completed")
        .order_by(AIAnalysis.created_at.desc())
        .limit(1)
    )
    suggestion = db.scalar(
        select(FilenameSuggestion.suggested_filename)
        .where(FilenameSuggestion.asset_id == asset.id)
        .order_by(FilenameSuggestion.created_at.desc())
        .limit(1)
    )
    tags = db.scalars(
        select(Tag.name)
        .join(AssetTag, AssetTag.tag_id == Tag.id)
        .where(AssetTag.asset_id == asset.id)
        .order_by(Tag.name)
    ).all()
    collections = db.execute(
        select(Collection.id, Collection.name)
        .join(CollectionAsset, CollectionAsset.collection_id == Collection.id)
        .where(CollectionAsset.asset_id == asset.id)
        .order_by(Collection.name)
    ).all()
    shared_into = db.scalars(select(LibraryShare.library_id).where(LibraryShare.asset_id == asset.id)).all()
    category = db.get(Category, asset.category_id) if asset.category_id else None
    meta = asset.asset_metadata
    return {
        "id": str(asset.id),
        "library_id": str(asset.library_id),
        "original_filename": asset.original_filename,
        "display_filename": asset.display_filename,
        "proposed_filename": suggestion or asset.display_filename,
        "description": analysis.description if analysis else None,
        "category": category.name if category else None,
        "tags": list(tags),
        "visible_text": analysis.visible_text if analysis else None,
        "confidence": analysis.confidence if analysis else None,
        "ai_model": analysis.model_id if analysis else None,
        "status": asset.status,
        "collections": [{"id": str(c.id), "name": c.name} for c in collections],
        "shared_into": [str(x) for x in shared_into],
        "is_mine": asset.uploaded_by == user.id,
        "can_edit": can_modify_asset(db, user, asset),
        "captured_at": meta.captured_at.isoformat() if meta and meta.captured_at else None,
        "camera": " ".join(x for x in [meta.camera_make, meta.camera_model] if x) if meta else None,
        "width": meta.width if meta else None,
        "height": meta.height if meta else None,
        "file_size": asset.file_size,
        "created_at": asset.created_at.isoformat(),
        "trashed_at": asset.trashed_at.isoformat() if asset.trashed_at else None,
    }


def get_or_create_collection(db: Session, user: User, library_id: uuid.UUID, name: str) -> Collection:
    name = name.strip()[:120] or "Uncategorized"
    db.execute(insert(Collection).values(library_id=library_id, name=name, created_by=user.id).on_conflict_do_nothing())
    return db.scalars(select(Collection).where(Collection.library_id == library_id, Collection.name == name)).one()


def decide(db: Session, user: User, asset: Asset, action: str, filename: str | None, collection: str | None) -> None:
    collection_id = None
    if action == "approve":
        suggestion = db.scalar(
            select(FilenameSuggestion.suggested_filename)
            .where(FilenameSuggestion.asset_id == asset.id)
            .order_by(FilenameSuggestion.created_at.desc())
            .limit(1)
        )
        asset.display_filename = clean_filename(filename or suggestion or asset.original_filename)
        category = db.get(Category, asset.category_id) if asset.category_id else None
        target = get_or_create_collection(
            db, user, asset.library_id, collection or (category.name if category else "Uncategorized")
        )
        db.execute(
            insert(CollectionAsset)
            .values(collection_id=target.id, asset_id=asset.id, added_by=user.id)
            .on_conflict_do_nothing()
        )
        collection_id = target.id
        asset.status = "approved"
    else:
        asset.status = "rejected"
    db.add(
        ReviewAction(
            asset_id=asset.id,
            user_id=user.id,
            action=action,
            filename=asset.display_filename if action == "approve" else None,
            collection_id=collection_id,
        )
    )
    record(
        db,
        user.id,
        "asset.approved" if action == "approve" else "asset.rejected",
        library_id=asset.library_id,
        target_type="asset",
        target_id=str(asset.id),
    )
    db.commit()


def share(db: Session, user: User, asset: Asset, target: LibraryAccess) -> None:
    if target.library.id == asset.library_id:
        return
    if target.library.kind != "family":
        raise FORBIDDEN
    db.execute(
        insert(LibraryShare)
        .values(library_id=target.library.id, asset_id=asset.id, shared_by=user.id)
        .on_conflict_do_nothing()
    )
    record(db, user.id, "asset.shared", library_id=target.library.id, target_type="asset", target_id=str(asset.id))
    db.commit()


def unshare(db: Session, user: User, asset: Asset, target: LibraryAccess) -> None:
    link = db.get(LibraryShare, (target.library.id, asset.id))
    if link is None:
        raise NOT_FOUND
    if not (link.shared_by == user.id or asset.uploaded_by == user.id or target.is_admin):
        raise FORBIDDEN
    db.delete(link)
    record(db, user.id, "asset.unshared", library_id=target.library.id, target_type="asset", target_id=str(asset.id))
    db.commit()


def trash(db: Session, user: User, asset: Asset) -> None:
    if asset.trashed_at is None:
        asset.trashed_at = datetime.now(UTC)
        record(db, user.id, "asset.trashed", library_id=asset.library_id, target_type="asset", target_id=str(asset.id))
        db.commit()


def restore(db: Session, user: User, asset: Asset) -> None:
    if asset.trashed_at is not None:
        asset.trashed_at = None
        record(db, user.id, "asset.restored", library_id=asset.library_id, target_type="asset", target_id=str(asset.id))
        db.commit()


def delete_permanently(db: Session, storage: Storage, user: User, asset: Asset) -> int:
    """Delete a photo the user has already moved to Trash. Frees its storage. Returns bytes freed."""
    if asset.trashed_at is None:
        raise FORBIDDEN
    freed, key = asset.file_size, asset.storage_key
    record(
        db,
        user.id,
        "asset.deleted",
        library_id=asset.library_id,
        target_type="asset",
        target_id=str(asset.id),
        details={"bytes": freed},
    )
    db.delete(asset)
    db.commit()
    storage.delete(key)  # after the commit, so a failed commit never loses the file
    return freed


def empty_trash(db: Session, storage: Storage, user: User, access: LibraryAccess) -> tuple[int, int]:
    query = select(Asset).where(Asset.library_id == access.library.id, Asset.trashed_at.is_not(None))
    if not access.is_admin:
        query = query.where(Asset.uploaded_by == user.id)
    count = freed = 0
    for asset in db.scalars(query).all():
        freed += delete_permanently(db, storage, user, asset)
        count += 1
    return count, freed


def library_stats(db: Session, access: LibraryAccess) -> dict[str, int]:
    base = _assets_in_library(access.library.id).where(Asset.trashed_at.is_(None)).subquery()
    total = db.scalar(select(func.count()).select_from(base)) or 0
    pending = db.scalar(select(func.count()).select_from(base).where(base.c.status.in_(REVIEW_PENDING))) or 0
    approved = db.scalar(select(func.count()).select_from(base).where(base.c.status == "approved")) or 0
    owned_bytes = (
        db.scalar(select(func.coalesce(func.sum(Asset.file_size), 0)).where(Asset.library_id == access.library.id)) or 0
    )
    return {"total": total, "pending": pending, "approved": approved, "storage_bytes": int(owned_bytes)}


def delete_account(db: Session, storage: Storage, user: User) -> int:
    """Delete everything the user uploaded (in every library) and their personal library.

    The Cognito login itself is removed by an admin in Cognito (automated in Phase 5).
    """
    keys = list(db.scalars(select(Asset.storage_key).where(Asset.uploaded_by == user.id)).all())
    db.execute(delete(Asset).where(Asset.uploaded_by == user.id))
    db.execute(delete(Library).where(Library.kind == "personal", Library.owner_user_id == user.id))
    db.execute(delete(LibraryMember).where(LibraryMember.user_id == user.id))
    user.deleted_at = datetime.now(UTC)
    user.email = None
    user.display_name = None
    record(db, user.id, "user.deleted", details={"assets": len(keys)})
    db.commit()
    for key in keys:
        storage.delete(key)
    return len(keys)
