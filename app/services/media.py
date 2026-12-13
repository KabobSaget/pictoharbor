"""Image checks and EXIF extraction."""

import io
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from PIL import ExifTags, Image, ImageOps, UnidentifiedImageError

# File types the uploader accepts. HEIC/HEIF are stored but not decoded until a
# tested decoder is added (Phase 4), so they get the "unsupported_format" status.
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".tif", ".tiff", ".heic", ".heif"}
UNDECODABLE_EXTENSIONS = {".heic", ".heif"}

# Refuse images that would expand to more than ~90 megapixels (decompression bombs).
Image.MAX_IMAGE_PIXELS = 90_000_000

_FORMAT_TO_MIME = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
    "GIF": "image/gif",
    "TIFF": "image/tiff",
}

_EXIF_KEEP = {"Make", "Model", "DateTimeOriginal", "DateTime", "LensModel", "Orientation", "Software"}


@dataclass
class ImageInfo:
    mime_type: str | None = None
    width: int | None = None
    height: int | None = None
    captured_at: datetime | None = None
    camera_make: str | None = None
    camera_model: str | None = None
    exif: dict[str, Any] = field(default_factory=dict)


class InvalidImage(Exception):
    pass


def _heif_signature(data: bytes) -> bool:
    return len(data) > 12 and data[4:8] == b"ftyp" and data[8:12] in {b"heic", b"heix", b"mif1", b"msf1", b"hevc"}


def inspect_image(data: bytes, extension: str) -> ImageInfo:
    """Check the bytes really are an image of an accepted type and read its metadata."""
    if extension in UNDECODABLE_EXTENSIONS:
        if not _heif_signature(data):
            raise InvalidImage("not a HEIC/HEIF image")
        return ImageInfo(mime_type="image/heic" if extension == ".heic" else "image/heif")
    try:
        with Image.open(io.BytesIO(data)) as im:
            im.verify()
        with Image.open(io.BytesIO(data)) as im:
            info = ImageInfo(mime_type=_FORMAT_TO_MIME.get(im.format or ""), width=im.width, height=im.height)
            if info.mime_type is None:
                raise InvalidImage("unsupported image format")
            raw = im.getexif()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError) as exc:
        raise InvalidImage("file is not a readable image") from exc

    # DateTimeOriginal lives in the Exif sub-directory, not the top level.
    merged = {**dict(raw.items()), **dict(raw.get_ifd(ExifTags.IFD.Exif).items())}
    tags = {ExifTags.TAGS.get(k, str(k)): v for k, v in merged.items()}
    info.exif = {k: str(v)[:200] for k, v in tags.items() if k in _EXIF_KEEP}
    stamp = tags.get("DateTimeOriginal") or tags.get("DateTime")
    if stamp:
        try:
            info.captured_at = datetime.strptime(str(stamp).strip()[:19], "%Y:%m:%d %H:%M:%S")
        except ValueError:
            info.captured_at = None
    if tags.get("Make"):
        info.camera_make = str(tags["Make"]).strip()[:120]
    if tags.get("Model"):
        info.camera_model = str(tags["Model"]).strip()[:120]
    return info


def make_derivatives(data: bytes, sizes: dict[str, int]) -> dict[str, bytes]:
    """Small WebP copies for fast viewing, rotated to match the camera's orientation.

    Originals are never changed. Returns an empty dict for formats that can't be decoded yet.
    """
    out: dict[str, bytes] = {}
    try:
        with Image.open(io.BytesIO(data)) as src:
            image = ImageOps.exif_transpose(src)
            if image.mode not in ("RGB", "RGBA"):
                image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
            for name, longest in sizes.items():
                copy = image.copy()
                copy.thumbnail((longest, longest), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                copy.save(buf, format="WEBP", quality=80, method=4)
                out[name] = buf.getvalue()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError):
        return {}
    return out
