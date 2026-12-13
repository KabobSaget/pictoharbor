"""Process one photo in a background worker: check it, read EXIF, make thumbnails,
run AI analysis, and store the results.

Network work (S3, AI) happens first; all database changes are made in the caller's
transaction together with marking the job completed, so a retried or duplicated job
can never save results twice.
"""

import logging
import uuid
from datetime import datetime
from pathlib import PurePath

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.models import (
    FALLBACK_CATEGORY,
    AIAnalysis,
    Asset,
    AssetMetadata,
    AssetTag,
    Category,
    FilenameSuggestion,
    Job,
    NamingPreset,
    StorageLocation,
    Tag,
)
from app.services.ai import PROMPT_VERSION, AIProvider, AnalysisResult, normalize_category
from app.services.media import InvalidImage, inspect_image, make_derivatives
from app.services.storage import DERIVATIVE_SIZES, DERIVATIVE_STORAGE_CLASS, S3Storage, derivative_key

log = logging.getLogger(__name__)


def safe_subject(subject: str) -> str:
    cleaned = "".join(c if c.isalnum() else " " for c in subject)
    return "-".join(cleaned.split())[:55] or "photo"


def render_filename(pattern: str, *, when: datetime, subject: str, category: str, extension: str) -> str:
    name = (
        pattern.replace("{date}", when.strftime("%Y-%m-%d"))
        .replace("{subject}", safe_subject(subject))
        .replace("{category}", safe_subject(category))
    )
    return f"{name}{extension}"[:255]


def apply_result(
    db: Session, asset: Asset, result: AnalysisResult, provider: AIProvider, job_id: uuid.UUID | None = None
) -> None:
    result.category = normalize_category(result.category)
    analysis = AIAnalysis(
        asset_id=asset.id,
        job_id=job_id,
        provider=provider.name,
        model_id=provider.model_id,
        prompt_version=PROMPT_VERSION,
        status="completed",
        description=result.description,
        subject=result.subject,
        category_name=result.category,
        tags=result.tags,
        visible_text=result.visible_text,
        confidence=result.confidence,
    )
    db.add(analysis)
    db.flush()

    category = db.scalar(select(Category).where(Category.name == result.category))
    if category is None:
        category = db.scalar(select(Category).where(Category.name == FALLBACK_CATEGORY))
    asset.category_id = category.id if category else None

    for name in result.tags:
        db.execute(insert(Tag).values(library_id=asset.library_id, name=name).on_conflict_do_nothing())
        tag_id = db.scalar(select(Tag.id).where(Tag.library_id == asset.library_id, Tag.name == name))
        db.execute(insert(AssetTag).values(asset_id=asset.id, tag_id=tag_id, source="ai").on_conflict_do_nothing())

    preset = db.scalar(
        select(NamingPreset).where(NamingPreset.library_id == asset.library_id, NamingPreset.is_default.is_(True))
    )
    meta = db.get(AssetMetadata, asset.id)
    when = (meta.captured_at if meta and meta.captured_at else None) or asset.created_at
    extension = "." + asset.storage_key.rsplit(".", 1)[-1]
    db.add(
        FilenameSuggestion(
            asset_id=asset.id,
            analysis_id=analysis.id,
            preset_id=preset.id if preset else None,
            suggested_filename=render_filename(
                preset.pattern if preset else "{date}_{subject}",
                when=when,
                subject=result.subject,
                category=result.category,
                extension=extension,
            ),
        )
    )
    asset.status = "ready_for_review"


def process_asset(db: Session, storage: S3Storage, provider: AIProvider | None, job: Job) -> str:
    """Handle a `process_asset` job. Returns a short outcome. Raises to trigger a retry."""
    asset = db.get(Asset, job.asset_id) if job.asset_id else None
    if asset is None or asset.trashed_at is not None:
        return "cancelled"

    data = storage.read(asset.storage_key)
    extension = PurePath(asset.storage_key).suffix.lower()
    try:
        info = inspect_image(data, extension)
    except InvalidImage:
        asset.status = "invalid_image"  # kept for its owner to review and delete; never auto-deleted
        return "invalid_image"

    meta = db.get(AssetMetadata, asset.id)
    if meta is None:
        meta = AssetMetadata(asset_id=asset.id)
        db.add(meta)
    meta.captured_at = info.captured_at
    meta.camera_make = info.camera_make
    meta.camera_model = info.camera_model
    meta.width = info.width
    meta.height = info.height
    meta.exif = info.exif
    if info.mime_type:
        asset.mime_type = info.mime_type

    # Thumbnails: rewriting the same keys is harmless, so a retried job just overwrites them.
    existing = set(db.scalars(select(StorageLocation.kind).where(StorageLocation.asset_id == asset.id)).all())
    derivatives = make_derivatives(data, DERIVATIVE_SIZES)
    for kind, blob in derivatives.items():
        key = derivative_key(asset.library_id, asset.id, kind)
        storage.put(key, blob, "image/webp")
        if kind not in existing:
            db.add(
                StorageLocation(
                    asset_id=asset.id,
                    kind=kind,
                    bucket=storage.bucket,
                    key=key,
                    storage_class=DERIVATIVE_STORAGE_CLASS,
                    size=len(blob),
                    content_type="image/webp",
                )
            )
    db.flush()

    if provider is None:
        asset.status = "needs_ai_setup"
        return "needs_ai_setup"

    # The AI sees the 1,600 px WebP copy: smaller, cheaper, and works for every source format.
    ai_image, ai_type = (derivatives["large"], "image/webp") if "large" in derivatives else (data, asset.mime_type)
    result = provider.analyze(ai_image, ai_type or "image/jpeg")  # ProviderError -> retry
    apply_result(db, asset, result, provider, job_id=job.id)
    return "analyzed"
