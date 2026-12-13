"""Resumable uploads straight from the browser to private S3.

1. start:    the browser sends the file's name, size, SHA-256 and each part's SHA-256.
             The API checks type, size, permissions and duplicates, then returns one
             short-lived upload link per part (each link only accepts bytes matching that
             part's checksum).
2. upload:   the browser PUTs the parts to S3. Lost parts can be retried; expired links
             can be refreshed; a reloaded page can pick up where it stopped.
3. complete: the API joins the parts, re-reads the file to confirm the whole-file SHA-256
             and that it is a real image, then records the photo and makes thumbnails.
"""

import base64
import binascii
import hashlib
import math
import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import PurePath
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import Asset, AssetMetadata, StorageLocation, UploadPart, UploadSession, User
from app.services.access import NOT_FOUND, LibraryAccess
from app.services.assets import clean_filename
from app.services.audit import record
from app.services.media import IMAGE_EXTENSIONS, InvalidImage, inspect_image, make_derivatives
from app.services.storage import (
    DERIVATIVE_SIZES,
    DERIVATIVE_STORAGE_CLASS,
    ORIGINAL_STORAGE_CLASS,
    S3Storage,
    derivative_key,
    original_key,
)

SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")
MAX_PARTS = 10_000
CONTENT_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".heic": "image/heic",
    ".heif": "image/heif",
}


def _bad(message: str) -> HTTPException:
    return HTTPException(status.HTTP_400_BAD_REQUEST, message)


def _valid_part_checksum(value: str) -> bool:
    try:
        return len(base64.b64decode(value, validate=True)) == 32
    except (binascii.Error, ValueError):
        return False


@dataclass
class StartResult:
    duplicate_of: uuid.UUID | None = None
    session: UploadSession | None = None
    parts: list[dict[str, Any]] = field(default_factory=list)


def _part_links(
    storage: S3Storage, settings: Settings, session: UploadSession, checksums: dict[int, str], numbers: list[int]
) -> list[dict[str, Any]]:
    links = []
    for number in numbers:
        checksum = checksums[number]
        links.append(
            {
                "part_number": number,
                "url": storage.presign_part(
                    session.s3_key, session.s3_upload_id, number, checksum, settings.upload_url_ttl_seconds
                ),
                "headers": {"x-amz-checksum-sha256": checksum, "content-type": "application/octet-stream"},
            }
        )
    return links


def _checksums(db: Session, session: UploadSession) -> dict[int, str]:
    rows = db.scalars(select(UploadPart).where(UploadPart.session_id == session.id)).all()
    return {r.part_number: r.checksum_sha256 for r in rows}


def start_upload(
    db: Session,
    storage: S3Storage,
    settings: Settings,
    user: User,
    access: LibraryAccess,
    *,
    filename: str,
    size: int,
    sha256: str,
    part_checksums: list[str],
) -> StartResult:
    filename = clean_filename(filename)
    extension = PurePath(filename).suffix.lower()
    if extension not in IMAGE_EXTENSIONS:
        raise _bad("This file type isn't supported. Upload JPEG, PNG, WebP, GIF, TIFF or HEIC photos.")
    if size <= 0:
        raise _bad("The file is empty.")
    if size > settings.max_upload_bytes:
        raise _bad(f"Photos can be up to {settings.max_upload_bytes // (1024 * 1024)} MB.")
    sha256 = sha256.lower()
    if not SHA256_HEX.match(sha256):
        raise _bad("Missing or invalid file checksum.")
    part_count = math.ceil(size / settings.upload_part_size)
    if part_count > MAX_PARTS or len(part_checksums) != part_count:
        raise _bad(f"Expected {part_count} part checksums.")
    if not all(_valid_part_checksum(c) for c in part_checksums):
        raise _bad("Invalid part checksum.")

    library_id = access.library.id
    existing = db.scalar(select(Asset.id).where(Asset.library_id == library_id, Asset.sha256 == sha256))
    if existing is not None:
        return StartResult(duplicate_of=existing)

    now = datetime.now(UTC)
    # Same person, same file, same library, still in progress: resume it instead of starting over.
    resumable = db.scalar(
        select(UploadSession).where(
            UploadSession.user_id == user.id,
            UploadSession.library_id == library_id,
            UploadSession.sha256 == sha256,
            UploadSession.status == "uploading",
            UploadSession.expires_at > now,
            UploadSession.size == size,
            UploadSession.part_size == settings.upload_part_size,
        )
    )
    if resumable is not None:
        checksums = _checksums(db, resumable)
        if [checksums[n] for n in sorted(checksums)] == part_checksums:
            done = {int(p["PartNumber"]) for p in storage.list_parts(resumable.s3_key, resumable.s3_upload_id)}
            missing = [n for n in range(1, resumable.part_count + 1) if n not in done]
            return StartResult(session=resumable, parts=_part_links(storage, settings, resumable, checksums, missing))

    asset_id = uuid.uuid4()
    key = original_key(library_id, asset_id, extension)
    content_type = CONTENT_TYPES[extension]
    upload_id = storage.create_multipart(key, content_type)
    session = UploadSession(
        library_id=library_id,
        user_id=user.id,
        asset_id=asset_id,
        filename=filename,
        content_type=content_type,
        size=size,
        sha256=sha256,
        part_size=settings.upload_part_size,
        part_count=part_count,
        s3_key=key,
        s3_upload_id=upload_id,
        expires_at=now + timedelta(hours=settings.upload_session_hours),
    )
    db.add(session)
    db.flush()
    checksums = dict(enumerate(part_checksums, start=1))
    db.add_all(UploadPart(session_id=session.id, part_number=n, checksum_sha256=c) for n, c in checksums.items())
    record(db, user.id, "upload.started", library_id=library_id, target_type="upload", target_id=str(session.id))
    db.commit()
    return StartResult(session=session, parts=_part_links(storage, settings, session, checksums, list(checksums)))


def get_session(db: Session, user: User, session_id: uuid.UUID) -> UploadSession:
    session = db.get(UploadSession, session_id)
    if session is None or session.user_id != user.id:
        raise NOT_FOUND
    return session


def _require_active(db: Session, storage: S3Storage, session: UploadSession) -> None:
    if session.status != "uploading":
        raise HTTPException(status.HTTP_409_CONFLICT, f"This upload is already {session.status}.")
    if session.expires_at <= datetime.now(UTC):
        session.status = "expired"
        db.commit()
        storage.abort_multipart(session.s3_key, session.s3_upload_id)
        raise HTTPException(status.HTTP_410_GONE, "This upload expired. Please start it again.")


def refresh_links(
    db: Session, storage: S3Storage, settings: Settings, session: UploadSession, numbers: list[int]
) -> list[dict[str, Any]]:
    _require_active(db, storage, session)
    if any(n < 1 or n > session.part_count for n in numbers):
        raise _bad("Unknown part number.")
    return _part_links(storage, settings, session, _checksums(db, session), sorted(set(numbers)))


def uploaded_parts(db: Session, storage: S3Storage, session: UploadSession) -> list[int]:
    if session.status != "uploading":
        return []
    return sorted(int(p["PartNumber"]) for p in storage.list_parts(session.s3_key, session.s3_upload_id))


def _fail(db: Session, storage: S3Storage, session: UploadSession, message: str) -> HTTPException:
    session.status = "failed"
    session.error = message
    db.commit()
    storage.delete_many([session.s3_key])
    return _bad(message)


def complete_upload(db: Session, storage: S3Storage, user: User, session: UploadSession) -> tuple[Asset, bool]:
    """Finish the upload. Returns (photo, was_duplicate)."""
    _require_active(db, storage, session)
    parts = storage.list_parts(session.s3_key, session.s3_upload_id)
    present = {int(p["PartNumber"]) for p in parts}
    missing = [n for n in range(1, session.part_count + 1) if n not in present]
    if missing:
        raise HTTPException(status.HTTP_409_CONFLICT, f"{len(missing)} part(s) still need to be uploaded.")
    storage.complete_multipart(session.s3_key, session.s3_upload_id, parts)

    data = storage.read(session.s3_key)
    if len(data) != session.size or hashlib.sha256(data).hexdigest() != session.sha256:
        raise _fail(db, storage, session, "The uploaded file didn't match its checksum. Please try again.")
    extension = PurePath(session.filename).suffix.lower()
    try:
        info = inspect_image(data, extension)
    except InvalidImage:
        raise _fail(db, storage, session, "This file isn't a valid image.") from None

    derivatives = make_derivatives(data, DERIVATIVE_SIZES)
    keys_written: list[str] = []
    locations = [
        StorageLocation(
            asset_id=session.asset_id,
            kind="original",
            bucket=storage.bucket,
            key=session.s3_key,
            storage_class=ORIGINAL_STORAGE_CLASS,
            size=session.size,
            content_type=info.mime_type or session.content_type,
        )
    ]
    for kind, blob in derivatives.items():
        key = derivative_key(session.library_id, session.asset_id, kind)
        storage.put(key, blob, "image/webp")
        keys_written.append(key)
        locations.append(
            StorageLocation(
                asset_id=session.asset_id,
                kind=kind,
                bucket=storage.bucket,
                key=key,
                storage_class=DERIVATIVE_STORAGE_CLASS,
                size=len(blob),
                content_type="image/webp",
            )
        )

    asset = Asset(
        id=session.asset_id,
        library_id=session.library_id,
        uploaded_by=user.id,
        original_filename=session.filename,
        display_filename=session.filename,
        storage_key=session.s3_key,
        mime_type=info.mime_type or session.content_type,
        file_size=session.size,
        sha256=session.sha256,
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
    db.add_all(locations)
    session.status = "completed"
    session.completed_at = datetime.now(UTC)
    record(db, user.id, "asset.uploaded", library_id=session.library_id, target_type="asset", target_id=str(asset.id))
    try:
        db.commit()
    except IntegrityError:
        # The same photo finished uploading in another tab first: keep that one.
        db.rollback()
        storage.delete_many([session.s3_key, *keys_written])
        stored = db.get(UploadSession, session.id)
        if stored is not None:
            stored.status = "completed"
            stored.error = "duplicate"
            db.commit()
        original = db.scalars(
            select(Asset).where(Asset.library_id == session.library_id, Asset.sha256 == session.sha256)
        ).one()
        return original, True
    return asset, False


def abort_upload(db: Session, storage: S3Storage, user: User, session: UploadSession) -> None:
    if session.status != "uploading":
        return
    storage.abort_multipart(session.s3_key, session.s3_upload_id)
    session.status = "aborted"
    record(
        db, user.id, "upload.aborted", library_id=session.library_id, target_type="upload", target_id=str(session.id)
    )
    db.commit()
