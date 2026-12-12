"""Upload validation, AI analysis workflow, review/approval and search."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.routes import assets as asset_routes
from app.api.routes import libraries as library_routes
from app.db.models import AIAnalysis, AuditEvent
from app.db.session import get_sessionmaker
from app.services.ai import AnalysisResult, ProviderError
from tests.conftest import auth, jpeg_bytes, new_sub, personal_library, upload


class FakeProvider:
    name = "fake"
    model_id = "fake-vision-1"

    def __init__(self, result: AnalysisResult | None = None, fail: bool = False) -> None:
        self.result = result or AnalysisResult(
            description="A red sports car parked by the sea.",
            subject="Red Car",
            category="Vehicles & Motorsports",
            tags=["car", "red", "coast"],
            visible_text="PIT 7",
            confidence=88,
        )
        self.fail = fail
        self.calls = 0

    def analyze(self, image_path: Path, mime_type: str) -> AnalysisResult:
        self.calls += 1
        assert image_path.exists()
        if self.fail:
            raise ProviderError("Timeout")
        return self.result


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> FakeProvider:
    fake = FakeProvider()
    monkeypatch.setattr(library_routes, "get_provider", lambda settings: fake)
    monkeypatch.setattr(asset_routes, "get_provider", lambda settings: fake)
    return fake


# --- upload validation ---------------------------------------------------------------------


def _post(client: TestClient, sub: str, lib: str, files: list[tuple[str, bytes]]) -> dict[str, Any]:
    response = client.post(
        f"/api/libraries/{lib}/assets",
        headers=auth(sub),
        files=[("files", (name, data, "image/jpeg")) for name, data in files],
    )
    assert response.status_code == 200, response.text
    return dict(response.json())


def test_upload_rejections_are_reported(client: TestClient, settings: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    monkeypatch.setattr(settings, "max_upload_bytes", 4000)
    body = _post(
        client,
        sub,
        lib,
        [
            ("virus.exe", b"MZ..."),
            ("fake.jpg", b"this is not an image"),
            ("empty.jpg", b""),
            ("huge.jpg", jpeg_bytes(size=(1200, 1200)) + b"\0" * 5000),
            ("good.jpg", jpeg_bytes()),
        ],
    )
    reasons = {item["filename"]: item["rejected"] for item in body["items"]}
    assert reasons["virus.exe"] == "unsupported file type"
    assert reasons["fake.jpg"] == "not a valid image"
    assert reasons["empty.jpg"] == "empty file"
    assert reasons["huge.jpg"].startswith("larger than")
    assert reasons["good.jpg"] is None
    assert body["accepted"] == 1


def test_batch_limit(client: TestClient, settings: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    monkeypatch.setattr(settings, "max_files_per_batch", 2)
    response = client.post(
        f"/api/libraries/{lib}/assets",
        headers=auth(sub),
        files=[("files", (f"{i}.jpg", jpeg_bytes(), "image/jpeg")) for i in range(3)],
    )
    assert response.status_code == 400


def test_duplicates_are_per_library(client: TestClient) -> None:
    alice, bob = new_sub(), new_sub()
    lib_a, lib_b = personal_library(client, alice), personal_library(client, bob)
    data = jpeg_bytes("purple")
    first = upload(client, alice, lib_a, data)["items"][0]
    again = upload(client, alice, lib_a, data)["items"][0]
    assert again["duplicate"] is True and again["id"] == first["id"]
    # The same photo in someone else's library is not a duplicate, and reveals nothing.
    other = upload(client, bob, lib_b, data)["items"][0]
    assert other["duplicate"] is False and other["id"] != first["id"]


def test_path_in_filename_is_stripped(client: TestClient, tmp_storage: Path) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    item = upload(client, sub, lib, jpeg_bytes(), name="../../etc/passwd.jpg")["items"][0]
    assert item["filename"] == "passwd.jpg"
    stored = list(tmp_storage.rglob("*.jpg"))
    assert len(stored) == 1 and stored[0].is_relative_to(tmp_storage)
    assert stored[0].name == f"{item['id']}.jpg"


def test_exif_capture_date_and_camera_are_read(client: TestClient) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    upload(client, sub, lib, jpeg_bytes(taken="2024:07:04 18:30:00"))
    asset = client.get(f"/api/libraries/{lib}/assets", headers=auth(sub)).json()[0]
    assert asset["captured_at"] == "2024-07-04T18:30:00"
    assert asset["camera"] == "TestCam Model X"
    assert (asset["width"], asset["height"]) == (64, 48)


# --- AI analysis workflow ------------------------------------------------------------------


def test_without_ai_provider_photo_waits_for_setup(client: TestClient) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    upload(client, sub, lib, jpeg_bytes())
    assert client.get(f"/api/libraries/{lib}/assets", headers=auth(sub)).json()[0]["status"] == "needs_ai_setup"


def test_heic_gets_honest_status(client: TestClient, provider: FakeProvider) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    heic = b"\x00\x00\x00\x18ftypheic" + b"\x00" * 64
    upload(client, sub, lib, heic, name="IMG_0001.HEIC")
    asset = client.get(f"/api/libraries/{lib}/assets", headers=auth(sub)).json()[0]
    assert asset["status"] == "unsupported_format"
    assert provider.calls == 0


def test_analysis_results_are_stored_with_model_info(client: TestClient, provider: FakeProvider) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    upload(client, sub, lib, jpeg_bytes(taken="2024:07:04 18:30:00"), name="IMG_1234.jpg")
    asset = client.get(f"/api/libraries/{lib}/assets", headers=auth(sub)).json()[0]
    assert asset["status"] == "ready_for_review"
    assert asset["proposed_filename"] == "2024-07-04_Red-Car.jpg"
    assert asset["display_filename"] == "IMG_1234.jpg"  # nothing renamed before approval
    assert asset["category"] == "Vehicles & Motorsports"
    assert asset["tags"] == ["car", "coast", "red"]
    assert asset["ai_model"] == "fake-vision-1"
    with get_sessionmaker()() as db:
        row = db.scalars(select(AIAnalysis)).one()
        assert (row.provider, row.prompt_version, row.confidence) == ("fake", "2026-12-12.1", 88)


def test_failed_analysis_is_recorded_and_can_be_retried(client: TestClient, provider: FakeProvider) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    provider.fail = True
    photo = upload(client, sub, lib, jpeg_bytes())["items"][0]["id"]
    assert client.get(f"/api/assets/{photo}", headers=auth(sub)).json()["status"] == "analysis_error"
    with get_sessionmaker()() as db:
        assert db.scalars(select(AIAnalysis.error_message)).one() == "Timeout"

    provider.fail = False
    assert client.post(f"/api/assets/{photo}/reanalyze", headers=auth(sub)).status_code == 202
    assert client.get(f"/api/assets/{photo}", headers=auth(sub)).json()["status"] == "ready_for_review"


# --- review and approval -------------------------------------------------------------------


def test_approve_renames_display_and_files_into_collection(client: TestClient, provider: FakeProvider) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    photo = upload(client, sub, lib, jpeg_bytes())["items"][0]["id"]
    body = client.post(
        f"/api/assets/{photo}/decision",
        headers=auth(sub),
        json={"action": "approve", "filename": "beach-day.jpg", "collection": "Summer 2024"},
    ).json()
    assert body["status"] == "approved"
    assert body["display_filename"] == "beach-day.jpg"
    assert body["original_filename"] == "photo.jpg"  # the original is never renamed
    assert [c["name"] for c in body["collections"]] == ["Summer 2024"]
    stats = client.get(f"/api/libraries/{lib}/stats", headers=auth(sub)).json()
    assert stats["approved"] == 1 and stats["pending"] == 0


def test_approve_defaults_to_suggestion_and_category(client: TestClient, provider: FakeProvider) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    photo = upload(client, sub, lib, jpeg_bytes(taken="2023:01:02 03:04:05"))["items"][0]["id"]
    body = client.post(f"/api/assets/{photo}/decision", headers=auth(sub), json={"action": "approve"}).json()
    assert body["display_filename"] == "2023-01-02_Red-Car.jpg"
    assert [c["name"] for c in body["collections"]] == ["Vehicles & Motorsports"]


def test_reject_and_invalid_action(client: TestClient, provider: FakeProvider) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    photo = upload(client, sub, lib, jpeg_bytes())["items"][0]["id"]
    assert client.post(f"/api/assets/{photo}/decision", headers=auth(sub), json={"action": "delete"}).status_code == 422
    assert (
        client.post(f"/api/assets/{photo}/decision", headers=auth(sub), json={"action": "reject"}).json()["status"]
        == "rejected"
    )
    with get_sessionmaker()() as db:
        actions = set(db.scalars(select(AuditEvent.action)).all())
    assert {"asset.uploaded", "asset.rejected"} <= actions


# --- search --------------------------------------------------------------------------------


@pytest.mark.parametrize("term", ["coast", "sports car", "PIT 7", "vehicles", "IMG_9"])
def test_search_matches_tags_description_text_category_and_name(
    client: TestClient, provider: FakeProvider, term: str
) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    upload(client, sub, lib, jpeg_bytes("red"), name="IMG_9.jpg")
    provider.result = AnalysisResult(description="A bowl of soup", subject="Soup", category="Food", tags=["soup"])
    upload(client, sub, lib, jpeg_bytes("blue"), name="dinner.jpg")
    found = client.get(f"/api/libraries/{lib}/assets", params={"q": term}, headers=auth(sub)).json()
    assert [a["original_filename"] for a in found] == ["IMG_9.jpg"]


def test_search_never_crosses_libraries(client: TestClient, provider: FakeProvider) -> None:
    alice, bob = new_sub(), new_sub()
    upload(client, alice, personal_library(client, alice), jpeg_bytes())
    lib_b = personal_library(client, bob)
    assert client.get(f"/api/libraries/{lib_b}/assets", params={"q": "car"}, headers=auth(bob)).json() == []


def test_category_filter(client: TestClient, provider: FakeProvider) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    upload(client, sub, lib, jpeg_bytes())
    h = auth(sub)
    assert len(client.get(f"/api/libraries/{lib}/assets?category=Vehicles %26 Motorsports", headers=h).json()) == 1
    assert client.get(f"/api/libraries/{lib}/assets?category=Food", headers=h).json() == []
