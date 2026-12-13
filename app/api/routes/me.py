from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel

from app.auth.cognito import CognitoTokenVerifier, TokenError
from app.auth.deps import DB, CurrentUser, get_verifier
from app.services import access
from app.services.assets import delete_account
from app.services.provisioning import update_profile
from app.services.storage import get_storage

router = APIRouter(prefix="/api/me", tags=["me"])

DELETE_CONFIRMATION = "DELETE MY ACCOUNT"


def _profile(db: DB, user: CurrentUser) -> dict[str, object]:
    return {
        "id": str(user.id),
        "email": user.email,
        "display_name": user.display_name,
        "is_admin": user.is_admin,
        "libraries": [
            {"id": str(a.library.id), "name": a.library.name, "kind": a.library.kind, "role": a.role}
            for a in access.list_libraries(db, user)
        ],
    }


@router.get("")
def me(
    db: DB,
    user: CurrentUser,
    x_pictoharbor_id_token: Annotated[str | None, Header()] = None,
    verifier: CognitoTokenVerifier = Depends(get_verifier),
) -> dict[str, object]:
    """Current user and their libraries. An optional, verified ID token fills in email and name."""
    if x_pictoharbor_id_token:
        try:
            claims = verifier.verify_id_token(x_pictoharbor_id_token, expected_sub=user.cognito_sub)
            update_profile(db, user, email=claims.get("email"), name=claims.get("name") or claims.get("given_name"))
        except TokenError:
            pass  # profile details are optional; access is decided by the access token alone
    return _profile(db, user)


class DeleteAccount(BaseModel):
    confirm: str


@router.post("/delete")
def delete_me(body: DeleteAccount, db: DB, user: CurrentUser) -> dict[str, int]:
    if body.confirm != DELETE_CONFIRMATION:
        raise HTTPException(400, f'Type "{DELETE_CONFIRMATION}" to confirm.')
    removed = delete_account(db, get_storage(), user)
    return {"deleted_photos": removed}
