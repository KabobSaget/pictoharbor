"""Photo catalog operations: upload, listing/search, review, sharing, trash, delete."""

import uuid
from datetime import UTC, datetime
from pathlib import PurePath
from typing import Any

from sqlalchemy import Select, String, cast, delete, exists, false, func, or_, select, true
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.models import (
    DEFAULT_CATEGORIES,
    AIAnalysis,
    Asset,
    AssetTag,
    Category,
    Collection,
    CollectionAsset,
    FilenameSuggestion,
    Library,
    LibraryMember,
    LibraryShare,
    ReviewAction,
    StorageLocation,
    Tag,
    User,
)
from app.services import jobs
from app.services.access import FORBIDDEN, NOT_FOUND, LibraryAccess, can_modify_asset
from app.services.audit import record
from app.services.storage import S3Storage

REVIEW_PENDING = ("queued", "ready_for_review", "needs_ai_setup", "processing_failed", "invalid_image")
MAX_TAGS = 20
TAG_FOLDER_MIN = 2  # a tag used on this many photos gets its own folder


def clean_tags(names: list[str]) -> list[str]:
    """Lower-case, trimmed, de-duplicated tags (first spelling wins), at most MAX_TAGS."""
    out: list[str] = []
    for raw in names:
        name = " ".join(str(raw).split()).lower().lstrip("#")[:60]
        if name and name not in out:
            out.append(name)
    return out[:MAX_TAGS]


def clean_filename(name: str | None) -> str:
    base = PurePath((name or "photo.jpg").replace("\\", "/")).name.strip()
    return (base or "photo.jpg")[:255]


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
    tag: str | None = None,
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
    if tag:
        query = query.where(
            exists().where(AssetTag.asset_id == Asset.id, AssetTag.tag_id == Tag.id, Tag.name == clean_tags([tag])[0])
            if clean_tags([tag])
            else false()
        )
    if q:
        like = f"%{q.strip()[:100]}%"
        latest = (
            select(AIAnalysis.description, AIAnalysis.visible_text, AIAnalysis.tags)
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
                cast(latest.c.tags, String).ilike(like),  # the AI's suggested tags
                Asset.location.ilike(like),
                tag_match,
                cat_match,
            )
        )
    query = query.order_by(Asset.created_at.desc(), Asset.id).limit(min(limit, 200)).offset(max(offset, 0))
    return list(db.scalars(query).unique())


def _file_keys(db: Session, asset_ids: list[uuid.UUID]) -> list[str]:
    keys = list(db.scalars(select(StorageLocation.key).where(StorageLocation.asset_id.in_(asset_ids))).all())
    keys += list(db.scalars(select(Asset.storage_key).where(Asset.id.in_(asset_ids))).all())
    return sorted(set(keys))


def view_links(db: Session, storage: S3Storage, asset: Asset, ttl: int) -> dict[str, str | None]:
    rows = db.execute(
        select(StorageLocation.kind, StorageLocation.key).where(
            StorageLocation.asset_id == asset.id, StorageLocation.kind.in_(["thumb", "large"])
        )
    ).all()
    keys: dict[str, str] = {row[0]: row[1] for row in rows}
    return {
        "thumbnail_url": storage.presign_get(keys["thumb"], ttl) if "thumb" in keys else None,
        "preview_url": storage.presign_get(keys["large"], ttl) if "large" in keys else None,
    }


def serialize(
    db: Session, user: User, asset: Asset, storage: S3Storage | None = None, ttl: int = 300
) -> dict[str, Any]:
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
    suggested = [t for t in clean_tags(analysis.tags if analysis else []) if t not in tags]
    return {
        "id": str(asset.id),
        "library_id": str(asset.library_id),
        "original_filename": asset.original_filename,
        "display_filename": asset.display_filename,
        "proposed_filename": suggestion or asset.display_filename,
        "description": analysis.description if analysis else None,
        "category": category.name if category else None,
        "tags": list(tags),
        "suggested_tags": suggested,
        "location": asset.location,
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
        **(view_links(db, storage, asset, ttl) if storage else {"thumbnail_url": None, "preview_url": None}),
        "job": jobs.job_view(jobs.latest_for_asset(db, asset.id)),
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


def set_tags(db: Session, asset: Asset, names: list[str]) -> None:
    """Replace the photo's tags. Tags live in the photo's own library."""
    wanted = clean_tags(names)
    tag_ids: list[uuid.UUID] = []
    for name in wanted:
        db.execute(insert(Tag).values(library_id=asset.library_id, name=name).on_conflict_do_nothing())
        tag_ids.append(db.scalars(select(Tag.id).where(Tag.library_id == asset.library_id, Tag.name == name)).one())
    db.execute(delete(AssetTag).where(AssetTag.asset_id == asset.id, AssetTag.tag_id.not_in(tag_ids)))
    for tag_id in tag_ids:
        db.execute(insert(AssetTag).values(asset_id=asset.id, tag_id=tag_id, source="user").on_conflict_do_nothing())


def label(
    db: Session,
    user: User,
    asset: Asset,
    *,
    name: str | None = None,
    location: str | None = None,
    album: str | None = None,
    tags: list[str] | None = None,
) -> None:
    """Caption This: change any of a photo's name, location, album and tags. None leaves a field alone."""
    changed: list[str] = []
    if name is not None and name.strip():
        asset.display_filename = clean_filename(name)
        changed.append("name")
    if location is not None:
        asset.location = " ".join(location.split())[:200] or None
        changed.append("location")
    if album is not None and album.strip():
        target = get_or_create_collection(db, user, asset.library_id, album)
        db.execute(
            insert(CollectionAsset)
            .values(collection_id=target.id, asset_id=asset.id, added_by=user.id)
            .on_conflict_do_nothing()
        )
        changed.append("album")
    if tags is not None:
        set_tags(db, asset, tags)
        changed.append("tags")
    if changed:
        record(
            db,
            user.id,
            "asset.labeled",
            library_id=asset.library_id,
            target_type="asset",
            target_id=str(asset.id),
            details={"fields": changed},
        )
    db.commit()


def tag_folders(db: Session, storage: S3Storage | None, access: LibraryAccess, ttl: int = 300) -> list[dict[str, Any]]:
    """Tags used on at least TAG_FOLDER_MIN visible photos here, most-used first, each with a cover photo."""
    visible = _assets_in_library(access.library.id).where(Asset.trashed_at.is_(None)).subquery()
    rows = db.execute(
        select(Tag.name, func.count(func.distinct(AssetTag.asset_id)).label("n"))
        .join(AssetTag, AssetTag.tag_id == Tag.id)
        .where(AssetTag.asset_id.in_(select(visible.c.id)))
        .group_by(Tag.name)
        .having(func.count(func.distinct(AssetTag.asset_id)) >= TAG_FOLDER_MIN)
        .order_by(func.count(func.distinct(AssetTag.asset_id)).desc(), Tag.name)
    ).all()
    folders: list[dict[str, Any]] = []
    used: set[uuid.UUID] = set()  # give each folder a different cover photo when possible
    for name, count in rows:
        cover = None
        if storage is not None:
            newest = db.scalars(
                select(Asset)
                .where(
                    Asset.id.in_(select(visible.c.id)),
                    exists().where(AssetTag.asset_id == Asset.id, AssetTag.tag_id == Tag.id, Tag.name == name),
                )
                .order_by(Asset.created_at.desc(), Asset.id)
                .limit(TAG_FOLDER_MIN + 8)
            ).all()
            pick = next((a for a in newest if a.id not in used), newest[0] if newest else None)
            if pick is not None:
                used.add(pick.id)
                cover = view_links(db, storage, pick, ttl)["thumbnail_url"]
        folders.append({"name": name, "count": count, "cover_url": cover})
    return folders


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
        jobs.cancel_for_asset(db, asset.id)
        record(db, user.id, "asset.trashed", library_id=asset.library_id, target_type="asset", target_id=str(asset.id))
        db.commit()


def restore(db: Session, user: User, asset: Asset) -> None:
    if asset.trashed_at is not None:
        asset.trashed_at = None
        record(db, user.id, "asset.restored", library_id=asset.library_id, target_type="asset", target_id=str(asset.id))
        db.commit()


def delete_permanently(db: Session, storage: S3Storage, user: User, asset: Asset) -> int:
    """Delete a photo the user has already moved to Trash. Returns bytes freed.

    S3 versioning keeps a hidden copy for the safety window (30 days), then removes it.
    """
    if asset.trashed_at is None:
        raise FORBIDDEN
    freed, keys = asset.file_size, _file_keys(db, [asset.id])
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
    storage.delete_many(keys)  # after the commit, so a failed commit never loses a file
    return freed


def empty_trash(db: Session, storage: S3Storage, user: User, access: LibraryAccess) -> tuple[int, int]:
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


def category_tiles(
    db: Session, storage: S3Storage | None, access: LibraryAccess, ttl: int = 300
) -> list[dict[str, Any]]:
    """Every category with how many photos it holds here and a cover thumbnail (the newest photo).

    Counts include photos shared into this library and leave out photos in Trash. Categories
    are listed in the fixed order of DEFAULT_CATEGORIES, so tiles never jump around.
    """
    visible = _assets_in_library(access.library.id).where(Asset.trashed_at.is_(None)).subquery()
    counts: dict[int, int] = {
        row[0]: row[1]
        for row in db.execute(
            select(visible.c.category_id, func.count())
            .where(visible.c.category_id.is_not(None))
            .group_by(visible.c.category_id)
        ).all()
    }
    by_name = {c.name: c for c in db.scalars(select(Category)).all()}
    tiles: list[dict[str, Any]] = []
    for name in DEFAULT_CATEGORIES:
        category = by_name.get(name)
        count = counts.get(category.id, 0) if category else 0
        cover = None
        if category and count and storage is not None:
            newest = db.scalar(
                select(Asset)
                .where(Asset.id.in_(select(visible.c.id).where(visible.c.category_id == category.id)))
                .order_by(Asset.created_at.desc(), Asset.id)
                .limit(1)
            )
            if newest is not None:
                cover = view_links(db, storage, newest, ttl)["thumbnail_url"]
        tiles.append({"name": name, "count": count, "cover_url": cover})
    return tiles


def delete_account(db: Session, storage: S3Storage, user: User) -> int:
    """Delete everything the user uploaded (in every library) and their personal library.

    The Cognito login itself is removed by an admin in Cognito (automated in Phase 5).
    """
    asset_ids = list(db.scalars(select(Asset.id).where(Asset.uploaded_by == user.id)).all())
    keys = _file_keys(db, asset_ids)
    db.execute(delete(Asset).where(Asset.uploaded_by == user.id))
    db.execute(delete(Library).where(Library.kind == "personal", Library.owner_user_id == user.id))
    db.execute(delete(LibraryMember).where(LibraryMember.user_id == user.id))
    user.deleted_at = datetime.now(UTC)
    user.email = None
    user.display_name = None
    record(db, user.id, "user.deleted", details={"assets": len(asset_ids)})
    db.commit()
    storage.delete_many(keys)
    return len(asset_ids)
