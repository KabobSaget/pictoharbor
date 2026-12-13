"""Map Cognito identities to internal users and set up their libraries.

On first sign-in a user gets an internal UUID, a private library and membership in
the shared family library (The Snow Globe). Admin rights follow the Cognito admin
group on every request, so removing someone from the group takes effect at once.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.auth.cognito import Identity
from app.core.config import get_settings
from app.db.models import Library, LibraryMember, NamingPreset, User
from app.services.audit import record

DEFAULT_PRESET_PATTERN = "{date}_{subject}"
LAST_SEEN_RESOLUTION = timedelta(minutes=15)


def _add_default_preset(db: Session, library_id: object) -> None:
    db.execute(
        insert(NamingPreset)
        .values(library_id=library_id, name="Date and subject", pattern=DEFAULT_PRESET_PATTERN, is_default=True)
        .on_conflict_do_nothing()
    )


def get_family_library(db: Session) -> Library:
    family = db.scalar(select(Library).where(Library.kind == "family"))
    if family is None:
        db.execute(
            insert(Library)
            .values(name=get_settings().family_library_name, kind="family")
            .on_conflict_do_nothing(index_elements=["kind"], index_where=Library.kind == "family")
        )
        family = db.scalars(select(Library).where(Library.kind == "family")).one()
        _add_default_preset(db, family.id)
    return family


def _ensure_membership(db: Session, library_id: object, user_id: object, role: str) -> None:
    db.execute(
        insert(LibraryMember)
        .values(library_id=library_id, user_id=user_id, role=role)
        .on_conflict_do_update(index_elements=["library_id", "user_id"], set_={"role": role})
    )


def ensure_user(db: Session, identity: Identity, *, admin_group: str) -> User:
    is_admin = admin_group in identity.groups
    user = db.scalar(select(User).where(User.cognito_sub == identity.sub))
    now = datetime.now(UTC)

    if user is None:
        db.execute(
            insert(User)
            .values(cognito_sub=identity.sub, is_admin=is_admin, last_seen_at=now)
            .on_conflict_do_nothing(index_elements=["cognito_sub"])
        )
        user = db.scalars(select(User).where(User.cognito_sub == identity.sub)).one()
        if user.deleted_at is None:
            _provision_libraries(db, user)
            record(db, user.id, "user.provisioned", target_type="user", target_id=str(user.id))
        db.commit()
        return user

    if user.deleted_at is not None:
        return user

    changed = False
    if user.is_admin != is_admin:
        user.is_admin = is_admin
        family = get_family_library(db)
        _ensure_membership(db, family.id, user.id, "admin" if is_admin else "member")
        record(db, user.id, "user.admin_changed", details={"is_admin": is_admin})
        changed = True
    if user.last_seen_at is None or now - user.last_seen_at > LAST_SEEN_RESOLUTION:
        user.last_seen_at = now
        changed = True
    if changed:
        db.commit()
    return user


def _provision_libraries(db: Session, user: User) -> None:
    db.execute(
        insert(Library)
        .values(name="My Library", kind="personal", owner_user_id=user.id)
        .on_conflict_do_nothing(index_elements=["owner_user_id"], index_where=Library.kind == "personal")
    )
    personal = db.scalars(select(Library).where(Library.kind == "personal", Library.owner_user_id == user.id)).one()
    _ensure_membership(db, personal.id, user.id, "owner")
    _add_default_preset(db, personal.id)

    family = get_family_library(db)
    _ensure_membership(db, family.id, user.id, "admin" if user.is_admin else "member")


def update_profile(db: Session, user: User, *, email: str | None, name: str | None) -> None:
    if email and user.email != email:
        user.email = email[:320]
    if name and user.display_name != name:
        user.display_name = name[:120]
    db.commit()
