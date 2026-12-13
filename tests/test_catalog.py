"""Upload validation, AI analysis workflow, review/approval and search."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.models import AIAnalysis, AuditEvent
from app.db.session import get_sessionmaker
from app.services.ai import PROMPT_VERSION, AnalysisResult, ProviderError
from tests.conftest import RUNNER, auth, heic_bytes, jpeg_bytes, new_sub, personal_library, stored_keys, upload


class FakeProvider:
    name = "fake"
    model_id = "fake-vision-1"

    def __init__(self, result: AnalysisResult | None = None, fail: bool = False) -> None:
        self.result = result or AnalysisResult(
            description="A red sports car parked by the sea.",
            subject="Red Car",
            category="Cars & vehicles",
            tags=["car", "red", "coast"],
            visible_text="PIT 7",
            confidence=88,
        )
        self.fail = fail
        self.calls = 0

    def analyze(self, image: bytes, mime_type: str) -> AnalysisResult:
        self.calls += 1
        # The AI sees the 1,600 px WebP copy made by the worker.
        assert image[:4] == b"RIFF" and mime_type == "image/webp"
        if self.fail:
            raise ProviderError("Timeout")
        return self.result


@pytest.fixture
def provider(jobs_runner: Any) -> FakeProvider:
    fake = FakeProvider()
    jobs_runner.provider = fake
    return fake


# --- upload validation ---------------------------------------------------------------------


def test_duplicates_are_per_library(client: TestClient) -> None:
    alice, bob = new_sub(), new_sub()
    lib_a, lib_b = personal_library(client, alice), personal_library(client, bob)
    data = jpeg_bytes("purple")
    first = upload(client, alice, lib_a, data)
    again = upload(client, alice, lib_a, data)
    assert again["duplicate"] is True and again["id"] == first["id"]
    # The same photo in someone else's library is not a duplicate, and reveals nothing.
    other = upload(client, bob, lib_b, data)
    assert other["duplicate"] is False and other["id"] != first["id"]


def test_path_in_filename_is_stripped(client: TestClient, s3: Any) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    item = upload(client, sub, lib, jpeg_bytes(), name="../../etc/passwd.jpg")
    assert item["filename"] == "passwd.jpg"
    # Storage keys are built by the server from IDs, never from the filename.
    assert f"originals/{lib}/{item['id']}.jpg" in stored_keys(s3)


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


def test_heic_photos_get_thumbnails_and_analysis(client: TestClient, provider: FakeProvider) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    upload(client, sub, lib, heic_bytes(), name="IMG_0001.HEIC")
    asset = client.get(f"/api/libraries/{lib}/assets", headers=auth(sub)).json()[0]
    assert asset["status"] == "approved"  # no approval step
    assert asset["thumbnail_url"] is not None
    assert (asset["width"], asset["height"]) == (320, 240)
    assert provider.calls == 1


def test_fake_image_is_flagged_not_deleted(client: TestClient, provider: FakeProvider, s3: Any) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    fake = b"\x00\x00\x00\x18ftypheic" + b"\x00" * 64  # HEIC header, no picture inside
    photo = upload(client, sub, lib, fake, name="IMG_0002.HEIC")["id"]
    asset = client.get(f"/api/assets/{photo}", headers=auth(sub)).json()
    assert asset["status"] == "invalid_image"
    assert asset["job"]["status"] == "completed"
    assert f"originals/{lib}/{photo}.heic" in stored_keys(s3)  # kept for its owner to delete
    assert provider.calls == 0


def test_analysis_shows_photo_at_once_with_ai_name_and_tag_suggestions(
    client: TestClient, provider: FakeProvider
) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    upload(client, sub, lib, jpeg_bytes(taken="2024:07:04 18:30:00"), name="IMG_1234.jpg")
    asset = client.get(f"/api/libraries/{lib}/assets", headers=auth(sub)).json()[0]
    assert asset["status"] == "approved"  # nobody has to approve it
    assert asset["proposed_filename"] == "2024-07-04_Red-Car.jpg"
    assert asset["display_filename"] == "2024-07-04_Red-Car.jpg"
    assert asset["original_filename"] == "IMG_1234.jpg"  # the original name is kept
    assert asset["category"] == "Cars & vehicles"
    assert asset["tags"] == []  # the AI only suggests tags
    assert asset["suggested_tags"] == ["car", "red", "coast"]
    assert asset["location"] is None
    assert asset["ai_model"] == "fake-vision-1"
    with get_sessionmaker()() as db:
        row = db.scalars(select(AIAnalysis)).one()
        assert (row.provider, row.prompt_version, row.confidence) == ("fake", PROMPT_VERSION, 88)


def test_failed_processing_shows_retry_and_retry_works(
    client: TestClient, provider: FakeProvider, settings: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "job_retry_delays_seconds", "0,0")  # no waiting in this test
    sub = new_sub()
    lib = personal_library(client, sub)
    provider.fail = True
    photo = upload(client, sub, lib, jpeg_bytes())["id"]
    asset = client.get(f"/api/assets/{photo}", headers=auth(sub)).json()
    assert asset["status"] == "processing_failed"
    assert asset["job"] == {
        "id": asset["job"]["id"],
        "status": "failed",
        "attempts": 3,
        "max_attempts": 3,
        "error": "ProviderError: Timeout",
    }
    assert provider.calls == 3

    provider.fail = False
    assert client.post(f"/api/assets/{photo}/reanalyze", headers=auth(sub)).status_code == 202
    RUNNER.run()
    asset = client.get(f"/api/assets/{photo}", headers=auth(sub)).json()
    assert asset["status"] == "approved"
    assert asset["job"]["status"] == "completed"
    with get_sessionmaker()() as db:
        assert db.scalars(select(AIAnalysis.status)).all() == ["completed"]


# --- review and approval -------------------------------------------------------------------


def test_approve_renames_display_and_files_into_collection(client: TestClient, provider: FakeProvider) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    photo = upload(client, sub, lib, jpeg_bytes())["id"]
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
    photo = upload(client, sub, lib, jpeg_bytes(taken="2023:01:02 03:04:05"))["id"]
    body = client.post(f"/api/assets/{photo}/decision", headers=auth(sub), json={"action": "approve"}).json()
    assert body["display_filename"] == "2023-01-02_Red-Car.jpg"
    assert [c["name"] for c in body["collections"]] == ["Cars & vehicles"]


def test_reject_and_invalid_action(client: TestClient, provider: FakeProvider) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    photo = upload(client, sub, lib, jpeg_bytes())["id"]
    assert client.post(f"/api/assets/{photo}/decision", headers=auth(sub), json={"action": "delete"}).status_code == 422
    assert (
        client.post(f"/api/assets/{photo}/decision", headers=auth(sub), json={"action": "reject"}).json()["status"]
        == "rejected"
    )
    with get_sessionmaker()() as db:
        actions = set(db.scalars(select(AuditEvent.action)).all())
    assert {"asset.uploaded", "asset.rejected"} <= actions


# --- labels (Caption This) and tags ----------------------------------------------------------


def test_label_sets_name_location_album_and_tags(client: TestClient, provider: FakeProvider) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    photo = upload(client, sub, lib, jpeg_bytes())["id"]
    body = client.patch(
        f"/api/assets/{photo}",
        headers=auth(sub),
        json={
            "name": "Grandpa's car.jpg",
            "location": "  Laguna   Seca ",
            "album": "Race day",
            "tags": ["Porsche", "#race car", "porsche", "  "],
        },
    ).json()
    assert body["display_filename"] == "Grandpa's car.jpg"
    assert body["location"] == "Laguna Seca"
    assert [c["name"] for c in body["collections"]] == ["Race day"]
    assert body["tags"] == ["porsche", "race car"]  # trimmed, lower-case, no duplicates
    assert body["suggested_tags"] == ["car", "red", "coast"]  # AI ideas not yet used

    # Fields left out stay as they are; tags are replaced as a whole; an empty location clears it.
    body = client.patch(f"/api/assets/{photo}", headers=auth(sub), json={"tags": ["car"], "location": ""}).json()
    assert body["display_filename"] == "Grandpa's car.jpg"
    assert body["tags"] == ["car"] and body["location"] is None
    assert body["suggested_tags"] == ["red", "coast"]
    with get_sessionmaker()() as db:
        assert "asset.labeled" in set(db.scalars(select(AuditEvent.action)).all())


def test_label_name_survives_a_retry(client: TestClient, provider: FakeProvider) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    photo = upload(client, sub, lib, jpeg_bytes())["id"]
    client.patch(f"/api/assets/{photo}", headers=auth(sub), json={"name": "mine.jpg"})
    assert client.post(f"/api/assets/{photo}/reanalyze", headers=auth(sub)).status_code == 202
    RUNNER.run()
    assert client.get(f"/api/assets/{photo}", headers=auth(sub)).json()["display_filename"] == "mine.jpg"


def test_only_people_who_can_edit_may_label(client: TestClient, provider: FakeProvider) -> None:
    alice, bob = new_sub(), new_sub()
    photo = upload(client, alice, personal_library(client, alice), jpeg_bytes())["id"]
    assert client.patch(f"/api/assets/{photo}", headers=auth(bob), json={"name": "x.jpg"}).status_code == 404
    too_many = {"tags": [f"t{i}" for i in range(51)]}
    assert client.patch(f"/api/assets/{photo}", headers=auth(alice), json=too_many).status_code == 422


def test_tag_folders_need_two_photos_and_filter_by_tag(client: TestClient, provider: FakeProvider) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    h = auth(sub)
    a = upload(client, sub, lib, jpeg_bytes("red"))["id"]
    b = upload(client, sub, lib, jpeg_bytes("blue"))["id"]
    c = upload(client, sub, lib, jpeg_bytes("green"))["id"]
    client.patch(f"/api/assets/{a}", headers=h, json={"tags": ["beach", "hawaii"]})
    client.patch(f"/api/assets/{b}", headers=h, json={"tags": ["beach", "hawaii"]})
    client.patch(f"/api/assets/{c}", headers=h, json={"tags": ["beach", "dog"]})
    folders = client.get(f"/api/libraries/{lib}/tags", headers=h).json()
    assert [(f["name"], f["count"]) for f in folders] == [("beach", 3), ("hawaii", 2)]  # "dog" is used once
    assert all(f["cover_url"] for f in folders)
    covers = [f["cover_url"].split("?")[0] for f in folders]
    assert len(set(covers)) == 2  # each folder gets a different cover when it can
    found = client.get(f"/api/libraries/{lib}/assets", params={"tag": "Hawaii"}, headers=h).json()
    assert sorted(x["id"] for x in found) == sorted([a, b])
    client.post(f"/api/assets/{b}/trash", headers=h)  # Trash doesn't count
    assert [f["name"] for f in client.get(f"/api/libraries/{lib}/tags", headers=h).json()] == ["beach"]
    other = new_sub()
    assert client.get(f"/api/libraries/{lib}/tags", headers=auth(other)).status_code == 404


def test_search_finds_location(client: TestClient, provider: FakeProvider) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    photo = upload(client, sub, lib, jpeg_bytes())["id"]
    client.patch(f"/api/assets/{photo}", headers=auth(sub), json={"location": "Maui, Hawaii"})
    found = client.get(f"/api/libraries/{lib}/assets", params={"q": "maui"}, headers=auth(sub)).json()
    assert [x["id"] for x in found] == [photo]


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
    assert len(client.get(f"/api/libraries/{lib}/assets?category=Cars %26 vehicles", headers=h).json()) == 1
    assert client.get(f"/api/libraries/{lib}/assets?category=Food", headers=h).json() == []


def test_category_tiles_count_photos_and_pick_a_cover(client: TestClient, provider: FakeProvider) -> None:
    from app.db.models import DEFAULT_CATEGORIES

    sub = new_sub()
    lib = personal_library(client, sub)
    h = auth(sub)
    empty = client.get(f"/api/libraries/{lib}/categories", headers=h).json()
    assert [t["name"] for t in empty] == DEFAULT_CATEGORIES  # fixed order, so tiles never jump around
    assert all(t["count"] == 0 and t["cover_url"] is None for t in empty)

    upload(client, sub, lib, jpeg_bytes())
    upload(client, sub, lib, jpeg_bytes(color="green"))
    tiles = {t["name"]: t for t in client.get(f"/api/libraries/{lib}/categories", headers=h).json()}
    assert tiles["Cars & vehicles"]["count"] == 2
    assert tiles["Cars & vehicles"]["cover_url"]
    assert tiles["Cats"]["count"] == 0

    photo = client.get(f"/api/libraries/{lib}/assets", headers=h).json()[0]["id"]
    client.post(f"/api/assets/{photo}/trash", headers=h)
    tiles = {t["name"]: t for t in client.get(f"/api/libraries/{lib}/categories", headers=h).json()}
    assert tiles["Cars & vehicles"]["count"] == 1  # Trash isn't counted


def test_category_tiles_are_private_to_members(client: TestClient, provider: FakeProvider) -> None:
    owner, stranger = new_sub(), new_sub()
    lib = personal_library(client, owner)
    personal_library(client, stranger)
    assert client.get(f"/api/libraries/{lib}/categories", headers=auth(stranger)).status_code == 404


def test_old_and_unknown_ai_categories_are_mapped(client: TestClient, provider: FakeProvider) -> None:
    provider.result.category = "Animals"  # an answer in the old category list
    sub = new_sub()
    lib = personal_library(client, sub)
    upload(client, sub, lib, jpeg_bytes())
    assert client.get(f"/api/libraries/{lib}/assets", headers=auth(sub)).json()[0]["category"] == "Other animals"
