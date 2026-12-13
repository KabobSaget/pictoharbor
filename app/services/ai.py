"""AI image-analysis providers behind one interface.

Providers: "bedrock" (Amazon Nova Lite, the default in AWS), "openai" (the MVP's
provider) and "none". Analysis runs only in the SQS workers.
"""

import base64
import json
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.core.config import Settings

PROMPT_VERSION = "2026-12-12.1"

PROMPT = """Analyze this photograph for a personal photo library. Return JSON only with:
description (one concise factual sentence), category (one of People, Animals, Plants & Nature, \
Vehicles & Motorsports, Travel & Locations, Sports, Events, Architecture, Food, Products, Documents, \
Screenshots, Artwork, Miscellaneous), subject (short filename-safe subject), tags (array of 3-8 concise \
tags), visible_text (text clearly readable in image or empty string), confidence (integer 0-100). \
Do not identify people by name, infer sensitive traits, or invent species, locations, dates, or events. \
If uncertain, say so."""


@dataclass
class AnalysisResult:
    description: str = ""
    subject: str = ""
    category: str = "Miscellaneous"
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
        category=str(payload.get("category") or "Miscellaneous")[:60],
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


def get_provider(settings: Settings) -> AIProvider | None:
    if settings.ai_provider == "bedrock":
        import boto3

        client = boto3.client("bedrock-runtime", region_name=settings.aws_region)
        return BedrockProvider(settings.bedrock_model_id, client)
    if settings.ai_provider == "openai" and settings.openai_api_key:
        return OpenAIProvider(settings.openai_api_key, settings.openai_vision_model)
    return None
