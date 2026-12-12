"""Amazon Cognito token verification.

PictoHarbor never handles passwords. The browser signs in with Cognito's managed
login (authorization code + PKCE) and sends the Cognito *access token* as a
Bearer token. This module checks the token's signature against the user pool's
published keys (JWKS) and validates issuer, app client, token type and expiry.
"""

from dataclasses import dataclass, field
from typing import Any, Protocol

import jwt


class TokenError(Exception):
    """Raised when a token is missing, malformed, expired or not issued for this app."""


class SigningKeySource(Protocol):
    def get_signing_key_from_jwt(self, token: str) -> Any: ...


@dataclass(frozen=True)
class Identity:
    sub: str
    username: str | None
    groups: tuple[str, ...] = field(default_factory=tuple)


ALGORITHMS = ["RS256"]
LEEWAY_SECONDS = 30


class CognitoTokenVerifier:
    def __init__(self, issuer: str, client_id: str, keys: SigningKeySource) -> None:
        self.issuer = issuer
        self.client_id = client_id
        self._keys = keys

    def _decode(self, token: str, *, audience: str | None) -> dict[str, Any]:
        try:
            signing_key = self._keys.get_signing_key_from_jwt(token)
            key = getattr(signing_key, "key", signing_key)
            claims: dict[str, Any] = jwt.decode(
                token,
                key,
                algorithms=ALGORITHMS,
                issuer=self.issuer,
                audience=audience,
                leeway=LEEWAY_SECONDS,
                options={
                    "require": ["exp", "iat", "iss", "sub", "token_use"],
                    "verify_aud": audience is not None,
                },
            )
        except jwt.PyJWTError as exc:
            raise TokenError("invalid token") from exc
        except Exception as exc:  # key lookup failures (unknown kid, JWKS fetch errors)
            raise TokenError("invalid token") from exc
        return claims

    def verify_access_token(self, token: str) -> Identity:
        claims = self._decode(token, audience=None)
        if claims.get("token_use") != "access":
            raise TokenError("not an access token")
        if claims.get("client_id") != self.client_id:
            raise TokenError("token issued for a different app client")
        groups = claims.get("cognito:groups") or []
        if not isinstance(groups, list):
            groups = []
        return Identity(sub=str(claims["sub"]), username=claims.get("username"), groups=tuple(groups))

    def verify_id_token(self, token: str, expected_sub: str) -> dict[str, Any]:
        """Validate an ID token (used only to read the user's email and name)."""
        claims = self._decode(token, audience=self.client_id)
        if claims.get("token_use") != "id":
            raise TokenError("not an ID token")
        if claims.get("sub") != expected_sub:
            raise TokenError("ID token belongs to a different user")
        return claims
