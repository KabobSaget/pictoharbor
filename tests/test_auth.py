"""Token validation and first sign-in."""

import jwt
import pytest
from fastapi.testclient import TestClient

from app.auth.deps import get_verifier
from app.main import app
from tests.conftest import OTHER_KEY, PRIVATE_KEY, auth, make_token, new_sub


def test_health_is_public(client: TestClient) -> None:
    assert client.get("/api/health").status_code == 200


@pytest.mark.parametrize("header", [None, "", "Basic abc", "Bearer", "Bearer not-a-jwt"])
def test_missing_or_malformed_token_is_rejected(client: TestClient, header: str | None) -> None:
    headers = {"Authorization": header} if header is not None else {}
    response = client.get("/api/me", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"expires_in": -120},  # expired beyond the 30 s leeway
        {"issuer": "https://cognito-idp.us-west-2.amazonaws.com/us-west-2_OTHER"},
        {"client_id": "some-other-app"},
        {"token_use": "id"},  # ID token used where an access token is required
        {"key": OTHER_KEY},  # signed by someone else
        {"kid": "unknown-key"},
    ],
    ids=["expired", "wrong-issuer", "wrong-client", "id-token", "bad-signature", "unknown-kid"],
)
def test_invalid_tokens_are_rejected(client: TestClient, kwargs: dict[str, object]) -> None:
    assert client.get("/api/me", headers=auth(new_sub(), **kwargs)).status_code == 401


def test_unsigned_token_is_rejected(client: TestClient) -> None:
    token = jwt.encode({"sub": "x", "token_use": "access"}, key="", algorithm="none")
    assert client.get("/api/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_hs256_token_signed_with_public_key_is_rejected(client: TestClient) -> None:
    # Algorithm-confusion attack: only RS256 is accepted.
    from cryptography.hazmat.primitives import serialization

    pem = PRIVATE_KEY.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    token = jwt.encode(
        {"sub": "x", "token_use": "access", "client_id": "test-client-id"},
        pem.decode()[:32],
        algorithm="HS256",
        headers={"kid": "test-key-1"},
    )
    assert client.get("/api/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_auth_fails_closed_when_cognito_not_configured(client: TestClient) -> None:
    app.dependency_overrides.pop(get_verifier)
    get_verifier.cache_clear()
    from app.core.config import get_settings

    settings = get_settings()
    original = settings.cognito_user_pool_id
    settings.cognito_user_pool_id = ""
    try:
        assert client.get("/api/me", headers=auth(new_sub())).status_code == 503
    finally:
        settings.cognito_user_pool_id = original
        get_verifier.cache_clear()


def test_first_sign_in_creates_user_and_libraries(client: TestClient) -> None:
    sub = new_sub()
    body = client.get("/api/me", headers=auth(sub)).json()
    kinds = {lib["kind"]: lib for lib in body["libraries"]}
    assert kinds["personal"]["name"] == "My Library"
    assert kinds["personal"]["role"] == "owner"
    assert kinds["family"]["name"] == "The Snow Globe"
    assert kinds["family"]["role"] == "member"
    assert body["is_admin"] is False
    # Internal ID is a UUID that is not the Cognito subject.
    assert body["id"] != sub

    again = client.get("/api/me", headers=auth(sub)).json()
    assert again["id"] == body["id"]
    assert len(again["libraries"]) == 2


def test_everyone_shares_one_family_library(client: TestClient) -> None:
    a = client.get("/api/me", headers=auth(new_sub())).json()["libraries"]
    b = client.get("/api/me", headers=auth(new_sub())).json()["libraries"]
    fam_a = next(lib["id"] for lib in a if lib["kind"] == "family")
    fam_b = next(lib["id"] for lib in b if lib["kind"] == "family")
    pers_a = next(lib["id"] for lib in a if lib["kind"] == "personal")
    pers_b = next(lib["id"] for lib in b if lib["kind"] == "personal")
    assert fam_a == fam_b
    assert pers_a != pers_b


def test_admin_group_follows_cognito(client: TestClient) -> None:
    sub = new_sub()
    body = client.get("/api/me", headers=auth(sub, groups=["pictoharbor-admins"])).json()
    assert body["is_admin"] is True
    assert next(lib for lib in body["libraries"] if lib["kind"] == "family")["role"] == "admin"

    demoted = client.get("/api/me", headers=auth(sub)).json()
    assert demoted["is_admin"] is False
    assert next(lib for lib in demoted["libraries"] if lib["kind"] == "family")["role"] == "member"


def test_verified_id_token_fills_profile(client: TestClient) -> None:
    sub = new_sub()
    id_token = make_token(sub, token_use="id", extra={"email": "kabob@example.com", "name": "Kabob"})
    body = client.get("/api/me", headers={**auth(sub), "X-PictoHarbor-ID-Token": id_token}).json()
    assert body["email"] == "kabob@example.com"
    assert body["display_name"] == "Kabob"


def test_id_token_for_another_user_is_ignored(client: TestClient) -> None:
    sub = new_sub()
    other = make_token(new_sub(), token_use="id", extra={"email": "intruder@example.com"})
    body = client.get("/api/me", headers={**auth(sub), "X-PictoHarbor-ID-Token": other}).json()
    assert body["email"] is None
