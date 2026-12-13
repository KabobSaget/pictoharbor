"""Run AI analysis for one photo and store the results.

Phase 2 still calls this from FastAPI BackgroundTasks for local development only.
Phase 4 moves it to dedicated SQS workers (durable, retried, idempotent).
"""

import logging
import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import (
    AIAnalysis,
    Asset,
    AssetMetadata,
    AssetTag,
    Category,
    FilenameSuggestion,
    NamingPreset,
    Tag,
)
from app.services.ai import PROMPT_VERSION, AIProvider, AnalysisResult, ProviderError
from app.services.media import UNDECODABLE_EXTENSIONS
from app.services.storage import S3Storage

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


def apply_result(db: Session, asset: Asset, result: AnalysisResult, provider: AIProvider) -> None:
    analysis = AIAnalysis(
        asset_id=asset.id,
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
        category = db.scalar(select(Category).where(Category.name == "Miscellaneous"))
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


def analyze_asset(
    asset_id: uuid.UUID,
    sessions: sessionmaker[Session],
    storage: S3Storage,
    provider: AIProvider | None,
) -> None:
    with sessions() as db:
        asset = db.get(Asset, asset_id)
        if asset is None or asset.trashed_at is not None:
            return
        extension = "." + asset.storage_key.rsplit(".", 1)[-1]
        if extension in UNDECODABLE_EXTENSIONS:
            asset.status = "unsupported_format"
        elif provider is None:
            asset.status = "needs_ai_setup"
        else:
            try:
                result = provider.analyze(storage.read(asset.storage_key), asset.mime_type or "image/jpeg")
                apply_result(db, asset, result, provider)
            except ProviderError as exc:
                log.warning("AI analysis failed for asset %s: %s", asset.id, exc)
                db.add(
                    AIAnalysis(
                        asset_id=asset.id,
                        provider=provider.name,
                        model_id=provider.model_id,
                        prompt_version=PROMPT_VERSION,
                        status="failed",
                        error_message=str(exc)[:500],
                    )
                )
                asset.status = "analysis_error"
        db.commit()
