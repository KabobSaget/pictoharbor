"""AI image-analysis providers behind one interface.

Providers: "ollama" (a free vision model running on the family server, the default when
self-hosted), "bedrock" (Amazon Nova Lite), "openai" (the MVP's provider) and "none".
Analysis runs only in the background workers.
"""

import base64
import io
import json
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.core.config import Settings

PROMPT_VERSION = "2026-12-13.1"

CATEGORY_CHOICES = (
    "People, Cats, Dogs, Other animals, Cars & vehicles, Nature, Places & travel, Parties & holidays, "
    "Sports & games, Food, Home & things, Art & crafts, Documents & screenshots, Everything else"
)

PROMPT = f"""Analyze this photograph for a family photo library. Return JSON only with:
description (one concise factual sentence), category (exactly one of {CATEGORY_CHOICES}; use Cats or \
Dogs when a cat or dog is the main subject), subject (short filename-safe subject), tags (array of 3-8 \
concise tags), visible_text (text clearly readable in image or empty string), confidence (integer 0-100). \
Do not identify people by name, infer sensitive traits, or invent species, locations, dates, or events. \
If uncertain, say so."""

# Older or near-miss answers mapped to the current categories.
CATEGORY_ALIASES = {
    "animals": "Other animals",
    "animal": "Other animals",
    "pets": "Other animals",
    "cat": "Cats",
    "dog": "Dogs",
    "plants & nature": "Nature",
    "vehicles & motorsports": "Cars & vehicles",
    "vehicles": "Cars & vehicles",
    "cars": "Cars & vehicles",
    "travel & locations": "Places & travel",
    "architecture": "Places & travel",
    "travel": "Places & travel",
    "events": "Parties & holidays",
    "sports": "Sports & games",
    "products": "Home & things",
    "documents": "Documents & screenshots",
    "screenshots": "Documents & screenshots",
    "artwork": "Art & crafts",
    "miscellaneous": "Everything else",
    "other": "Everything else",
}


def normalize_category(value: object) -> str:
    """Returns one of the current categories, mapping old names and anything unknown."""
    from app.db.models import DEFAULT_CATEGORIES, FALLBACK_CATEGORY

    text = str(value or "").strip()
    by_lower = {c.lower(): c for c in DEFAULT_CATEGORIES}
    return by_lower.get(text.lower()) or CATEGORY_ALIASES.get(text.lower()) or FALLBACK_CATEGORY


@dataclass
class AnalysisResult:
    description: str = ""
    subject: str = ""
    category: str = "Everything else"
    tags: list[str] = field(default_factory=list)
    visible_text: str = ""
    confidence: int = 0


class ProviderError(Exception):
    """The provider failed. The message must not contain secrets or image data."""


class AIProvider(Protocol):
    name: str
    model_id: str

    def analyze(self, image: bytes, mime_type: str) -> AnalysisResult: ...


def parse_result(payload: dict[str, object]) -> AnalysisResult:
    raw_tags = payload.get("tags") or []
    tags = [str(t).strip().lower()[:60] for t in raw_tags if str(t).strip()] if isinstance(raw_tags, list) else []
    try:
        confidence = max(0, min(100, int(str(payload.get("confidence") or 0))))
    except ValueError:
        confidence = 0
    return AnalysisResult(
        description=str(payload.get("description") or "")[:2000],
        subject=str(payload.get("subject") or "photo")[:120],
        category=normalize_category(payload.get("category")),
        tags=tags[:8],
        visible_text=str(payload.get("visible_text") or "")[:4000],
        confidence=confidence,
    )


class OpenAIProvider:
    name = "openai"

    def __init__(self, api_key: str, model_id: str) -> None:
        self._api_key = api_key
        self.model_id = model_id

    def analyze(self, image: bytes, mime_type: str) -> AnalysisResult:
        from openai import OpenAI

        encoded = base64.b64encode(image).decode("ascii")
        try:
            client = OpenAI(api_key=self._api_key)
            response = client.chat.completions.create(
                model=self.model_id,
                response_format={"type": "json_object"},
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": PROMPT},
                            {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{encoded}"}},
                        ],
                    }
                ],
                max_tokens=500,
            )
            return parse_result(_json_from_text(response.choices[0].message.content or "{}"))
        except Exception as exc:  # noqa: BLE001 - any SDK failure; only the type name is kept
            raise ProviderError(type(exc).__name__) from None


def _json_from_text(text: str) -> dict[str, object]:
    """Models sometimes wrap JSON in ``` fences or add a sentence; keep only the object."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ProviderError("NoJSON")
    try:
        value = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        raise ProviderError("BadJSON") from None
    if not isinstance(value, dict):
        raise ProviderError("BadJSON")
    return value


_BEDROCK_FORMATS = {"image/jpeg": "jpeg", "image/png": "png", "image/gif": "gif", "image/webp": "webp"}


class BedrockProvider:
    """Amazon Bedrock (Nova Lite by default) via the Converse API. Images never leave AWS."""

    name = "bedrock"

    def __init__(self, model_id: str, client: Any) -> None:
        self.model_id = model_id
        self._client = client

    def analyze(self, image: bytes, mime_type: str) -> AnalysisResult:
        image_format = _BEDROCK_FORMATS.get(mime_type)
        if image_format is None:
            raise ProviderError("UnsupportedImageType")
        try:
            response = self._client.converse(
                modelId=self.model_id,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"image": {"format": image_format, "source": {"bytes": image}}},
                            {"text": PROMPT},
                        ],
                    }
                ],
                inferenceConfig={"maxTokens": 500, "temperature": 0},
            )
        except Exception as exc:  # noqa: BLE001 - any AWS failure; only the type name is kept
            raise ProviderError(type(exc).__name__) from None
        parts = response.get("output", {}).get("message", {}).get("content", [])
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
        return parse_result(_json_from_text(text))


class OllamaProvider:
    """A local vision model served by Ollama (https://ollama.com). Photos never leave the server."""

    name = "ollama"

    def __init__(self, base_url: str, model_id: str, timeout: float, client: Any | None = None) -> None:
        import httpx

        self.model_id = model_id
        self._url = base_url.rstrip("/") + "/api/chat"
        self._http = client or httpx.Client(timeout=timeout)

    @staticmethod
    def _as_jpeg(image: bytes, mime_type: str) -> bytes:
        """Ollama reliably reads JPEG and PNG; the worker sends WebP, so convert it."""
        if mime_type in ("image/jpeg", "image/png"):
            return image
        from PIL import Image

        try:
            with Image.open(io.BytesIO(image)) as img:
                out = io.BytesIO()
                img.convert("RGB").save(out, format="JPEG", quality=90)
                return out.getvalue()
        except Exception:  # noqa: BLE001 - undecodable input
            raise ProviderError("UnsupportedImageType") from None

    def analyze(self, image: bytes, mime_type: str) -> AnalysisResult:
        body = {
            "model": self.model_id,
            "messages": [
                {
                    "role": "user",
                    "content": PROMPT,
                    "images": [base64.b64encode(self._as_jpeg(image, mime_type)).decode("ascii")],
                }
            ],
            "stream": False,
            "format": "json",
            "keep_alive": "30m",  # keep the model in memory between photos
            "options": {"temperature": 0, "num_predict": 500},
        }
        try:
            response = self._http.post(self._url, json=body)
        except Exception as exc:  # noqa: BLE001 - connection/timeout errors; keep the type name only
            raise ProviderError(type(exc).__name__) from None
        if response.status_code == 404:
            raise ProviderError("ModelNotPulled")  # run: ollama pull <model>
        if response.status_code >= 400:
            raise ProviderError(f"HTTP{response.status_code}")
        try:
            text = str(response.json().get("message", {}).get("content", ""))
        except ValueError:
            raise ProviderError("BadJSON") from None
        return parse_result(_json_from_text(text))


def get_provider(settings: Settings) -> AIProvider | None:
    if settings.ai_provider == "ollama":
        return OllamaProvider(settings.ollama_url, settings.ollama_model, settings.ollama_timeout_seconds)
    if settings.ai_provider == "bedrock":
        import boto3

        client = boto3.client("bedrock-runtime", region_name=settings.aws_region)
        return BedrockProvider(settings.bedrock_model_id, client)
    if settings.ai_provider == "openai" and settings.openai_api_key:
        return OpenAIProvider(settings.openai_api_key, settings.openai_vision_model)
    return None
