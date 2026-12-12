"""AI image-analysis providers behind one interface.

Providers: "none" (default until Phase 4) and "openai" (the MVP's provider).
Amazon Bedrock with Nova Lite becomes the default provider in Phase 4, when analysis
moves to the SQS workers.
"""

import base64
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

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

    def analyze(self, image_path: Path, mime_type: str) -> AnalysisResult: ...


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

    def analyze(self, image_path: Path, mime_type: str) -> AnalysisResult:
        from openai import OpenAI

        encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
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
            return parse_result(json.loads(response.choices[0].message.content or "{}"))
        except Exception as exc:  # noqa: BLE001 - any SDK failure; only the type name is kept
            raise ProviderError(type(exc).__name__) from None


def get_provider(settings: Settings) -> AIProvider | None:
    if settings.ai_provider == "openai" and settings.openai_api_key:
        return OpenAIProvider(settings.openai_api_key, settings.openai_vision_model)
    return None
