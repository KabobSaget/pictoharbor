"""FastAPI dependencies that turn a Bearer token into an internal user."""

from functools import lru_cache
from typing import Annotated

import jwt
from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.auth.cognito import CognitoTokenVerifier, Identity, TokenError
from app.core.config import get_settings
from app.db.models import User
from app.db.session import get_db
from app.services.provisioning import ensure_user

_UNAUTHORIZED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Sign-in required.",
    headers={"WWW-Authenticate": "Bearer"},
)


@lru_cache
def get_verifier() -> CognitoTokenVerifier:
    settings = get_settings()
    if not settings.cognito_configured:
        # Fail closed: without Cognito settings nobody can sign in.
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Authentication is not configured.")
    keys = jwt.PyJWKClient(f"{settings.cognito_issuer}/.well-known/jwks.json", cache_keys=True, lifespan=3600)
    return CognitoTokenVerifier(settings.cognito_issuer, settings.cognito_app_client_id, keys)


def get_identity(
    authorization: Annotated[str | None, Header()] = None,
    verifier: CognitoTokenVerifier = Depends(get_verifier),
) -> Identity:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise _UNAUTHORIZED
    token = authorization[7:].strip()
    try:
        return verifier.verify_access_token(token)
    except TokenError:
        raise _UNAUTHORIZED from None


def get_current_user(
    identity: Identity = Depends(get_identity),
    db: Session = Depends(get_db),
) -> User:
    user = ensure_user(db, identity, admin_group=get_settings().cognito_admin_group)
    if user.deleted_at is not None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account has been deleted.")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
DB = Annotated[Session, Depends(get_db)]
