"""Phase 3: resumable uploads to private S3, integrity checks, thumbnails, bucket rules."""

import hashlib
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.models import StorageLocation, UploadSession
from app.db.session import get_sessionmaker
from app.services.s3_setup import app_access_policy, https_only_policy, lifecycle_rules
from tests.conftest import (
    PART_SIZE,
    TEST_BUCKET,
    auth,
    jpeg_bytes,
    new_sub,
    part_checksums,
    personal_library,
    put_parts,
    start_upload,
    stored_keys,
    upload,
)


def big_jpeg() -> bytes:
    """A real JPEG padded past one 8 MB part, so the upload needs two parts."""
    return jpeg_bytes() + b"\0" * (PART_SIZE + 1024)


# --- starting an upload ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "size_delta", "message"),
    [
        ("virus.exe", 0, "file type isn't supported"),
        ("photo.jpg", None, "The file is empty"),
    ],
)
def test_start_rejects_bad_files(client: TestClient, name: str, size_delta: int | None, message: str) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    data = jpeg_bytes()
    overrides: dict[str, Any] = {"size": 0} if size_delta is None else {}
    response = start_upload(client, sub, lib, data, name, **overrides)
    assert response.status_code in (400, 422)
    if response.status_code == 400:
        assert message in response.json()["detail"]


def test_start_rejects_oversize_before_any_upload(client: TestClient, settings: Any, monkeypatch: Any, s3: Any) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    monkeypatch.setattr(settings, "max_upload_bytes", 1000)
    response = start_upload(client, sub, lib, jpeg_bytes(size=(600, 600)))
    assert response.status_code == 400
    assert response.json()["detail"].startswith("Photos can be up to")
    assert s3.list_multipart_uploads(Bucket=TEST_BUCKET).get("Uploads", []) == []


def test_start_requires_one_checksum_per_part(client: TestClient) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    data = big_jpeg()
    response = start_upload(client, sub, lib, data, part_checksums=part_checksums(data)[:1])
    assert response.status_code == 400
    assert "Expected 2 part checksums" in response.json()["detail"]


def test_upload_links_are_short_lived_and_bound_to_part_checksum(client: TestClient) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    data = big_jpeg()
    body = start_upload(client, sub, lib, data).json()
    assert [p["part_number"] for p in body["parts"]] == [1, 2]
    for part, checksum in zip(body["parts"], part_checksums(data), strict=True):
        query = parse_qs(urlparse(part["url"]).query)
        assert query["X-Amz-Expires"] == ["900"]  # 15 minutes
        # The checksum header is part of the signature, so S3 accepts only these exact bytes.
        assert "x-amz-checksum-sha256" in query["X-Amz-SignedHeaders"][0]
        assert part["headers"]["x-amz-checksum-sha256"] == checksum
        assert "X-Amz-Credential" in query  # signed, no keys handed out


def test_originals_use_intelligent_tiering_and_thumbnails_standard(client: TestClient, s3: Any) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    photo = upload(client, sub, lib, jpeg_bytes(size=(2400, 1200)))["id"]
    with get_sessionmaker()() as db:
        rows = {r.kind: r for r in db.scalars(select(StorageLocation).where(StorageLocation.asset_id == photo))}
    assert set(rows) == {"original", "thumb", "large"}
    assert s3.head_object(Bucket=TEST_BUCKET, Key=rows["original"].key)["StorageClass"] == "INTELLIGENT_TIERING"
    assert s3.head_object(Bucket=TEST_BUCKET, Key=rows["thumb"].key).get("StorageClass", "STANDARD") == "STANDARD"
    assert s3.head_object(Bucket=TEST_BUCKET, Key=rows["original"].key)["ServerSideEncryption"] == "AES256"
    from io import BytesIO

    from PIL import Image

    thumb = Image.open(BytesIO(s3.get_object(Bucket=TEST_BUCKET, Key=rows["thumb"].key)["Body"].read()))
    large = Image.open(BytesIO(s3.get_object(Bucket=TEST_BUCKET, Key=rows["large"].key)["Body"].read()))
    assert thumb.format == "WEBP" and max(thumb.size) == 400
    assert large.format == "WEBP" and max(large.size) == 1600


def test_multi_part_upload_and_resume(client: TestClient) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    data = big_jpeg()
    first = start_upload(client, sub, lib, data).json()
    put_parts(data, first["parts"][:1])  # connection drops after part 1

    status = client.get(f"/api/uploads/{first['upload_id']}", headers=auth(sub)).json()
    assert status["uploaded_parts"] == [1]

    # Reloading the page and choosing the same file resumes the same upload with only part 2 left.
    again = start_upload(client, sub, lib, data).json()
    assert again["upload_id"] == first["upload_id"]
    assert [p["part_number"] for p in again["parts"]] == [2]

    # Completing too early is refused.
    early = client.post(f"/api/uploads/{first['upload_id']}/complete", headers=auth(sub))
    assert early.status_code == 409

    fresh = client.post(f"/api/uploads/{first['upload_id']}/parts", headers=auth(sub), json={"part_numbers": [2]})
    put_parts(data, fresh.json()["parts"])
    done = client.post(f"/api/uploads/{first['upload_id']}/complete", headers=auth(sub))
    assert done.status_code == 200
    assert done.json()["asset"]["file_size"] == len(data)


def test_checksum_mismatch_is_rejected_and_file_removed(client: TestClient, s3: Any) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    real = jpeg_bytes("red")
    # The part checksums are right, but the declared whole-file SHA-256 is not.
    body = start_upload(client, sub, lib, real, sha256=hashlib.sha256(b"something else").hexdigest()).json()
    put_parts(real, body["parts"])
    response = client.post(f"/api/uploads/{body['upload_id']}/complete", headers=auth(sub))
    assert response.status_code == 400
    assert "didn't match its checksum" in response.json()["detail"]
    assert stored_keys(s3) == []
    status = client.get(f"/api/uploads/{body['upload_id']}", headers=auth(sub)).json()
    assert status["status"] == "failed"


def test_non_image_with_image_name_is_rejected(client: TestClient, s3: Any) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    data = b"definitely not a photo"
    body = start_upload(client, sub, lib, data, "fake.jpg").json()
    put_parts(data, body["parts"])
    response = client.post(f"/api/uploads/{body['upload_id']}/complete", headers=auth(sub))
    assert response.status_code == 400
    assert response.json()["detail"] == "This file isn't a valid image."
    assert stored_keys(s3) == []


def test_duplicate_is_detected_before_uploading(client: TestClient, s3: Any) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    data = jpeg_bytes("green")
    first = upload(client, sub, lib, data)
    response = start_upload(client, sub, lib, data).json()
    assert response == {
        "duplicate": True,
        "asset_id": first["id"],
        "upload_id": None,
        "part_size": None,
        "expires_at": None,
        "parts": [],
    }
    assert s3.list_multipart_uploads(Bucket=TEST_BUCKET).get("Uploads", []) == []


def test_other_people_cannot_touch_my_upload(client: TestClient) -> None:
    alice, bob = new_sub(), new_sub()
    lib = personal_library(client, alice)
    personal_library(client, bob)
    body = start_upload(client, alice, lib, jpeg_bytes()).json()
    upload_id = body["upload_id"]
    bob_h = auth(bob)
    assert client.get(f"/api/uploads/{upload_id}", headers=bob_h).status_code == 404
    assert client.post(f"/api/uploads/{upload_id}/parts", headers=bob_h, json={"part_numbers": [1]}).status_code == 404
    assert client.post(f"/api/uploads/{upload_id}/complete", headers=bob_h).status_code == 404
    assert client.delete(f"/api/uploads/{upload_id}", headers=bob_h).status_code == 404
    # And Bob can't start an upload into Alice's library.
    assert start_upload(client, bob, lib, jpeg_bytes()).status_code == 404


def test_cancel_aborts_the_s3_upload(client: TestClient, s3: Any) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    body = start_upload(client, sub, lib, jpeg_bytes()).json()
    assert client.delete(f"/api/uploads/{body['upload_id']}", headers=auth(sub)).status_code == 204
    assert s3.list_multipart_uploads(Bucket=TEST_BUCKET).get("Uploads", []) == []
    assert client.get(f"/api/uploads/{body['upload_id']}", headers=auth(sub)).json()["status"] == "aborted"
    assert client.post(f"/api/uploads/{body['upload_id']}/complete", headers=auth(sub)).status_code == 409


def test_expired_upload_cannot_be_completed(client: TestClient) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    data = jpeg_bytes()
    body = start_upload(client, sub, lib, data).json()
    put_parts(data, body["parts"])
    with get_sessionmaker()() as db:
        session = db.get(UploadSession, body["upload_id"])
        assert session is not None
        session.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        db.commit()
    response = client.post(f"/api/uploads/{body['upload_id']}/complete", headers=auth(sub))
    assert response.status_code == 410


def test_heic_is_stored_without_thumbnails(client: TestClient, s3: Any) -> None:
    sub = new_sub()
    lib = personal_library(client, sub)
    heic = b"\x00\x00\x00\x18ftypheic" + b"\x00" * 64
    photo = upload(client, sub, lib, heic, name="IMG_0002.HEIC")["id"]
    asset = client.get(f"/api/assets/{photo}", headers=auth(sub)).json()
    assert asset["thumbnail_url"] is None
    assert stored_keys(s3) == [f"originals/{lib}/{photo}.heic"]


# --- bucket rules ----------------------------------------------------------------------------


def test_bucket_is_private_encrypted_versioned_with_lifecycle(s3: Any) -> None:
    pab = s3.get_public_access_block(Bucket=TEST_BUCKET)["PublicAccessBlockConfiguration"]
    assert all(pab.values()) and len(pab) == 4
    owner = s3.get_bucket_ownership_controls(Bucket=TEST_BUCKET)["OwnershipControls"]["Rules"][0]
    assert owner["ObjectOwnership"] == "BucketOwnerEnforced"
    rule = s3.get_bucket_encryption(Bucket=TEST_BUCKET)["ServerSideEncryptionConfiguration"]["Rules"][0]
    assert rule["ApplyServerSideEncryptionByDefault"]["SSEAlgorithm"] == "AES256"
    assert s3.get_bucket_versioning(Bucket=TEST_BUCKET)["Status"] == "Enabled"
    rules = {r["ID"]: r for r in s3.get_bucket_lifecycle_configuration(Bucket=TEST_BUCKET)["Rules"]}
    assert rules["remove-deleted-photos-after-safety-window"]["NoncurrentVersionExpiration"]["NoncurrentDays"] == 30
    assert rules["remove-abandoned-uploads"]["AbortIncompleteMultipartUpload"]["DaysAfterInitiation"] == 3
    cors = s3.get_bucket_cors(Bucket=TEST_BUCKET)["CORSRules"][0]
    assert cors["AllowedOrigins"] == ["http://localhost:5173"]
    assert set(cors["AllowedMethods"]) == {"PUT", "GET", "HEAD"}


def test_rule_values_match_the_approved_policy() -> None:
    rules = lifecycle_rules(deleted_version_days=30, abandoned_upload_days=3)
    assert rules[0]["Expiration"] == {"ExpiredObjectDeleteMarker": True}
    statement = https_only_policy("b")["Statement"][0]
    assert statement["Effect"] == "Deny" and statement["Condition"] == {"Bool": {"aws:SecureTransport": "false"}}


def test_app_role_policy_is_least_privilege() -> None:
    statements = app_access_policy("pictoharbor-prod")["Statement"]
    assert len(statements) == 1
    actions = set(statements[0]["Action"])
    assert all(a.startswith("s3:") and "*" not in a for a in actions)
    assert not actions & {"s3:DeleteBucket", "s3:PutBucketPolicy", "s3:ListBucket", "s3:PutBucketAcl"}
    assert statements[0]["Resource"] == [
        "arn:aws:s3:::pictoharbor-prod/originals/*",
        "arn:aws:s3:::pictoharbor-prod/derivatives/*",
    ]


def test_local_bucket_script_refuses_real_aws(settings: Any, monkeypatch: Any) -> None:
    from scripts import configure_local_bucket

    monkeypatch.setattr(settings, "s3_endpoint_url", "")
    assert configure_local_bucket.main() == 1


def test_local_bucket_script_configures_emulator(settings: Any, monkeypatch: Any, s3: Any) -> None:
    from scripts import configure_local_bucket

    monkeypatch.setattr(settings, "s3_bucket", "pictoharbor-script-check")
    assert configure_local_bucket.main() == 0
    assert s3.get_bucket_versioning(Bucket="pictoharbor-script-check")["Status"] == "Enabled"
