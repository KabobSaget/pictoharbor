"""Authorization rules. Every route resolves libraries and photos through here.

Rules
- A user sees a library only if they are a member of it.
- A user sees a photo if they belong to the photo's own library, or to a library
  the photo has been shared into (The Snow Globe).
- Changing a photo (review, rename, share, trash, delete) is allowed for the person
  who uploaded it, or an admin of the photo's own library.
- Anything a user may not see is reported as "not found", so IDs can't be probed.
"""

import uuid
from dataclasses import dataclass

from fastapi import HTTPException, status
from sqlalchemy import exists, or_, select
from sqlalchemy.orm import Session

from app.db.models import Asset, Library, LibraryMember, LibraryShare, User

NOT_FOUND = HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
FORBIDDEN = HTTPException(status.HTTP_403_FORBIDDEN, "You don't have permission to do that.")


@dataclass(frozen=True)
class LibraryAccess:
    library: Library
    role: str

    @property
    def is_admin(self) -> bool:
        return self.role in {"owner", "admin"}


def member_library_ids(user: User):  # type: ignore[no-untyped-def]
    return select(LibraryMember.library_id).where(LibraryMember.user_id == user.id)


def get_library(db: Session, user: User, library_id: uuid.UUID) -> LibraryAccess:
    row = db.execute(
        select(Library, LibraryMember.role)
        .join(LibraryMember, LibraryMember.library_id == Library.id)
        .where(Library.id == library_id, LibraryMember.user_id == user.id)
    ).first()
    if row is None:
        raise NOT_FOUND
    return LibraryAccess(library=row[0], role=row[1])


def list_libraries(db: Session, user: User) -> list[LibraryAccess]:
    rows = db.execute(
        select(Library, LibraryMember.role)
        .join(LibraryMember, LibraryMember.library_id == Library.id)
        .where(LibraryMember.user_id == user.id)
        .order_by(Library.kind.desc(), Library.name)  # personal first, then family
    ).all()
    return [LibraryAccess(library=r[0], role=r[1]) for r in rows]


def visible_asset_condition(user: User):  # type: ignore[no-untyped-def]
    """SQL condition: the user may view this asset."""
    member_libs = member_library_ids(user)
    shared_into_member_lib = exists().where(LibraryShare.asset_id == Asset.id, LibraryShare.library_id.in_(member_libs))
    return or_(Asset.library_id.in_(member_libs), shared_into_member_lib)


def get_visible_asset(db: Session, user: User, asset_id: uuid.UUID, *, include_trashed: bool = False) -> Asset:
    query = select(Asset).where(Asset.id == asset_id, visible_asset_condition(user))
    asset = db.scalar(query)
    if asset is None:
        raise NOT_FOUND
    if asset.trashed_at is not None and not include_trashed:
        raise NOT_FOUND
    if asset.trashed_at is not None and not can_modify_asset(db, user, asset):
        # Only the owner (or library admin) can see their trash.
        raise NOT_FOUND
    return asset


def can_modify_asset(db: Session, user: User, asset: Asset) -> bool:
    if asset.uploaded_by == user.id:
        return True
    role = db.scalar(
        select(LibraryMember.role).where(LibraryMember.library_id == asset.library_id, LibraryMember.user_id == user.id)
    )
    return role in {"owner", "admin"}


def get_modifiable_asset(db: Session, user: User, asset_id: uuid.UUID, *, include_trashed: bool = False) -> Asset:
    asset = get_visible_asset(db, user, asset_id, include_trashed=include_trashed)
    if not can_modify_asset(db, user, asset):
        raise FORBIDDEN
    return asset
