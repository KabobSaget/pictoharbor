"""Library isolation, The Snow Globe sharing rules, trash and permanent delete."""

from pathlib import Path

from fastapi.testclient import TestClient

from tests.conftest import auth, family_library, jpeg_bytes, new_sub, personal_library, upload


def _photo(client: TestClient, sub: str, library_id: str, color: str = "red") -> str:
    item = upload(client, sub, library_id, jpeg_bytes(color))["items"][0]
    assert item["id"], item
    return str(item["id"])


# --- isolation between private libraries ------------------------------------------------


def test_private_library_is_invisible_to_others(client: TestClient) -> None:
    alice, bob = new_sub(), new_sub()
    lib_a = personal_library(client, alice)
    personal_library(client, bob)
    photo = _photo(client, alice, lib_a)

    bob_h = auth(bob)
    assert client.get(f"/api/libraries/{lib_a}/assets", headers=bob_h).status_code == 404
    assert client.get(f"/api/libraries/{lib_a}/stats", headers=bob_h).status_code == 404
    assert client.get(f"/api/libraries/{lib_a}/collections", headers=bob_h).status_code == 404
    assert client.get(f"/api/assets/{photo}", headers=bob_h).status_code == 404
    assert client.get(f"/api/assets/{photo}/image", headers=bob_h).status_code == 404
    assert client.post(f"/api/assets/{photo}/decision", headers=bob_h, json={"action": "approve"}).status_code == 404
    assert client.post(f"/api/assets/{photo}/trash", headers=bob_h).status_code == 404
    assert client.delete(f"/api/assets/{photo}", headers=bob_h).status_code == 404
    # Bob cannot upload into Alice's library either.
    response = client.post(
        f"/api/libraries/{lib_a}/assets", headers=bob_h, files=[("files", ("x.jpg", jpeg_bytes(), "image/jpeg"))]
    )
    assert response.status_code == 404


def test_unknown_ids_look_the_same_as_forbidden_ones(client: TestClient) -> None:
    sub = new_sub()
    personal_library(client, sub)
    missing = "00000000-0000-0000-0000-000000000000"
    assert client.get(f"/api/assets/{missing}", headers=auth(sub)).json() == {"detail": "Not found."}
    assert client.get(f"/api/libraries/{missing}/assets", headers=auth(sub)).status_code == 404


def test_owner_sees_their_own_photo(client: TestClient) -> None:
    alice = new_sub()
    lib = personal_library(client, alice)
    photo = _photo(client, alice, lib)
    listed = client.get(f"/api/libraries/{lib}/assets", headers=auth(alice)).json()
    assert [a["id"] for a in listed] == [photo]
    assert listed[0]["is_mine"] and listed[0]["can_edit"]
    image = client.get(f"/api/assets/{photo}/image", headers=auth(alice))
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/jpeg"


# --- The Snow Globe (shared family library) ------------------------------------------------


def test_share_to_snow_globe_and_unshare(client: TestClient) -> None:
    alice, bob = new_sub(), new_sub()
    lib_a = personal_library(client, alice)
    family = family_library(client, bob)
    photo = _photo(client, alice, lib_a)

    assert (
        client.post(f"/api/assets/{photo}/share", headers=auth(alice), json={"library_id": family}).status_code == 204
    )
    seen = client.get(f"/api/libraries/{family}/assets", headers=auth(bob)).json()
    assert [a["id"] for a in seen] == [photo]
    assert seen[0]["is_mine"] is False and seen[0]["can_edit"] is False
    assert client.get(f"/api/assets/{photo}/image", headers=auth(bob)).status_code == 200

    # Bob may look, but not change, trash or re-share Alice's photo.
    assert client.post(f"/api/assets/{photo}/decision", headers=auth(bob), json={"action": "reject"}).status_code == 403
    assert client.post(f"/api/assets/{photo}/trash", headers=auth(bob)).status_code == 403
    assert client.delete(f"/api/libraries/{family}/shares/{photo}", headers=auth(bob)).status_code == 403

    # Alice removes it from The Snow Globe; her original stays in her library.
    assert client.delete(f"/api/libraries/{family}/shares/{photo}", headers=auth(alice)).status_code == 204
    assert client.get(f"/api/libraries/{family}/assets", headers=auth(bob)).json() == []
    assert client.get(f"/api/assets/{photo}", headers=auth(bob)).status_code == 404
    assert [a["id"] for a in client.get(f"/api/libraries/{lib_a}/assets", headers=auth(alice)).json()] == [photo]


def test_cannot_share_into_someone_elses_private_library(client: TestClient) -> None:
    alice, bob = new_sub(), new_sub()
    lib_a = personal_library(client, alice)
    lib_b = personal_library(client, bob)
    photo = _photo(client, alice, lib_a)
    response = client.post(f"/api/assets/{photo}/share", headers=auth(alice), json={"library_id": lib_b})
    assert response.status_code == 404


def test_family_uploads_and_admin_rights(client: TestClient) -> None:
    admin, alice, bob = new_sub(), new_sub(), new_sub()
    family = family_library(client, admin, groups=["pictoharbor-admins"])
    family_library(client, alice)
    photo = _photo(client, bob, family_library(client, bob))

    assert [a["id"] for a in client.get(f"/api/libraries/{family}/assets", headers=auth(alice)).json()] == [photo]
    # Another member can't remove Bob's photo...
    assert client.post(f"/api/assets/{photo}/trash", headers=auth(alice)).status_code == 403
    # ...but the family library admin can.
    admin_h = auth(admin, groups=["pictoharbor-admins"])
    assert client.post(f"/api/assets/{photo}/trash", headers=admin_h).status_code == 204


def test_family_collections_are_shared(client: TestClient) -> None:
    alice, bob = new_sub(), new_sub()
    family = family_library(client, alice)
    family_library(client, bob)
    photo = _photo(client, alice, family)
    col = client.post(f"/api/libraries/{family}/collections", headers=auth(bob), json={"name": "Holidays"}).json()
    assert (
        client.post(
            f"/api/assets/{photo}/collections", headers=auth(bob), json={"collection_id": col["id"]}
        ).status_code
        == 204
    )
    listed = client.get(f"/api/libraries/{family}/assets?collection_id={col['id']}", headers=auth(alice)).json()
    assert [a["id"] for a in listed] == [photo]


def test_cannot_add_private_photo_to_family_collection_without_sharing(client: TestClient) -> None:
    alice = new_sub()
    lib = personal_library(client, alice)
    family = family_library(client, alice)
    photo = _photo(client, alice, lib)
    col = client.post(f"/api/libraries/{family}/collections", headers=auth(alice), json={"name": "Trip"}).json()
    response = client.post(f"/api/assets/{photo}/collections", headers=auth(alice), json={"collection_id": col["id"]})
    assert response.status_code == 403


# --- trash and permanent delete ------------------------------------------------------------


def test_trash_restore_and_permanent_delete_frees_storage(client: TestClient, tmp_storage: Path) -> None:
    alice = new_sub()
    lib = personal_library(client, alice)
    h = auth(alice)
    photo = _photo(client, alice, lib)
    files = list(tmp_storage.rglob("*.jpg"))
    assert len(files) == 1

    # Must go to Trash before it can be deleted for good.
    assert client.delete(f"/api/assets/{photo}", headers=h).status_code == 403

    assert client.post(f"/api/assets/{photo}/trash", headers=h).status_code == 204
    assert client.get(f"/api/libraries/{lib}/assets", headers=h).json() == []
    assert [a["id"] for a in client.get(f"/api/libraries/{lib}/assets?trashed=true", headers=h).json()] == [photo]

    assert client.post(f"/api/assets/{photo}/restore", headers=h).status_code == 204
    assert len(client.get(f"/api/libraries/{lib}/assets", headers=h).json()) == 1

    client.post(f"/api/assets/{photo}/trash", headers=h)
    response = client.delete(f"/api/assets/{photo}", headers=h)
    assert response.status_code == 200
    assert response.json()["bytes_freed"] > 0
    assert not files[0].exists()
    assert client.get(f"/api/libraries/{lib}/stats", headers=h).json()["storage_bytes"] == 0


def test_empty_trash_only_touches_own_photos(client: TestClient, tmp_storage: Path) -> None:
    alice, bob = new_sub(), new_sub()
    family = family_library(client, alice)
    family_library(client, bob)
    mine = _photo(client, alice, family, "red")
    theirs = _photo(client, bob, family, "blue")
    client.post(f"/api/assets/{mine}/trash", headers=auth(alice))
    client.post(f"/api/assets/{theirs}/trash", headers=auth(bob))

    result = client.post(f"/api/libraries/{family}/trash/empty", headers=auth(alice)).json()
    assert result["deleted"] == 1
    # Bob's trashed photo is untouched and invisible to Alice.
    assert [a["id"] for a in client.get(f"/api/libraries/{family}/assets?trashed=true", headers=auth(bob)).json()] == [
        theirs
    ]
    assert client.get(f"/api/libraries/{family}/assets?trashed=true", headers=auth(alice)).json() == []


def test_trashed_shared_photo_disappears_from_snow_globe(client: TestClient) -> None:
    alice, bob = new_sub(), new_sub()
    lib = personal_library(client, alice)
    family = family_library(client, bob)
    photo = _photo(client, alice, lib)
    client.post(f"/api/assets/{photo}/share", headers=auth(alice), json={"library_id": family})
    client.post(f"/api/assets/{photo}/trash", headers=auth(alice))
    assert client.get(f"/api/libraries/{family}/assets", headers=auth(bob)).json() == []
    assert client.get(f"/api/assets/{photo}", headers=auth(bob)).status_code == 404


# --- account deletion ----------------------------------------------------------------------


def test_account_deletion_removes_photos_and_blocks_access(client: TestClient, tmp_storage: Path) -> None:
    alice, bob = new_sub(), new_sub()
    lib = personal_library(client, alice)
    family = family_library(client, bob)
    _photo(client, alice, lib, "red")
    _photo(client, alice, family, "green")
    keep = _photo(client, bob, family, "blue")

    assert client.post("/api/me/delete", headers=auth(alice), json={"confirm": "yes"}).status_code == 400
    response = client.post("/api/me/delete", headers=auth(alice), json={"confirm": "DELETE MY ACCOUNT"})
    assert response.json() == {"deleted_photos": 2}
    assert len(list(tmp_storage.rglob("*.jpg"))) == 1
    assert client.get("/api/me", headers=auth(alice)).status_code == 403
    assert [a["id"] for a in client.get(f"/api/libraries/{family}/assets", headers=auth(bob)).json()] == [keep]
