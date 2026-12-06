"""Trusted operator-only recovery; never expose these functions as HTTP routes."""
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from werkzeug.security import generate_password_hash

from services.boxtrack_application.inventory_reads import InventoryAccessUnavailable, _require_uuidv7
from .database import require_local_auth_engine
from .identity import PASSWORD_METHOD, LocalPrincipal, validate_password
from .models import LocalOwner
from .sessions import _invalidate_all, _lock_owner


class OwnerNotFound(RuntimeError):
    """No provisioned owner matches the operator's explicit target."""


@dataclass(frozen=True)
class OwnerStatus:
    principal: LocalPrincipal
    enabled: bool


def _status(owner):
    _require_uuidv7(owner.account_id, "local account ID")
    _require_uuidv7(owner.group_id, "local household ID")
    return OwnerStatus(LocalPrincipal(owner.account_id, owner.group_id, owner.username),
                       owner.enabled)


def owner_status(engine, *, environ=None) -> OwnerStatus:
    """Read only non-secret identity fields for operator verification."""
    require_local_auth_engine(engine, environ=environ)
    try:
        with Session(engine) as session:
            owner = session.get(LocalOwner, 1)
            if owner is None:
                raise OwnerNotFound("Local owner is not provisioned")
            return _status(owner)
    except SQLAlchemyError:
        raise InventoryAccessUnavailable("Local identity store unavailable") from None


def reset_owner_password(engine, *, account_id: UUID, password: str, environ=None) -> OwnerStatus:
    """Replace an existing owner's hash and revoke all sessions atomically.

    Trust comes from operator access to the local credential database,
    not from a browser session, recovery link, or guessed username.
    Do not bootstrap, change ownership, enable an account, or reset the
    login budget. A new login still passes the existing rate limit.
    """
    require_local_auth_engine(engine, environ=environ)
    _require_uuidv7(account_id, "target local account ID")
    password_hash = generate_password_hash(validate_password(password), method=PASSWORD_METHOD)
    try:
        with Session(engine) as session, session.begin():
            owner = _lock_owner(session)
            if owner is None or owner.account_id != account_id:
                raise OwnerNotFound("Local owner does not match the requested account")
            owner.password_hash = password_hash
            # This is the same lock and epoch transition used by sign-out-all.
            # A password verification that started before reset cannot issue a
            # valid session with the previous epoch.
            _invalidate_all(session, owner)
            return _status(owner)
    except SQLAlchemyError:
        raise InventoryAccessUnavailable("Local identity store unavailable") from None
