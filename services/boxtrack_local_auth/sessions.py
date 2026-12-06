"""HA-only server-side sessions; not an HTTP/cookie implementation.

Use Python secrets and SHA-256 for unguessable opaque credentials, and the
existing SQLAlchemy transaction boundary for durable revocation. No JWT,
browser-stored identity, signing framework or process-local session cache.
"""
from dataclasses import dataclass, field
from hashlib import sha256
import re
from secrets import token_urlsafe
from time import time
from uuid import UUID

from sqlalchemy import delete, or_, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from uuid6 import uuid7

from services.boxtrack_application.inventory_reads import InventoryAccessUnavailable, _require_uuidv7
from .database import require_local_auth_engine
from .identity import InvalidCredentials, LocalIdentityStore, LocalPrincipal
from .models import LocalOwner, LocalSession

IDLE_SECONDS = 24 * 60 * 60
ABSOLUTE_SECONDS = 7 * 24 * 60 * 60
MAX_ACTIVE_SESSIONS = 20
_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}", re.ASCII)


class InvalidSession(ValueError):
    """Uniform invalid, expired, revoked or disabled-session failure."""


class SessionLimitReached(RuntimeError):
    """Owner must revoke a session before creating another."""


@dataclass(frozen=True)
class AuthenticatedSession:
    principal: LocalPrincipal
    session_id: UUID
    idle_expires_at: int
    absolute_expires_at: int


@dataclass(frozen=True)
class IssuedSession:
    session: AuthenticatedSession
    token: str = field(repr=False)


def _digest(token):
    if not isinstance(token, str) or not _TOKEN.fullmatch(token):
        raise InvalidSession("Sign in required")
    return sha256(token.encode("ascii")).hexdigest()


def _now():
    return int(time())


def _lock_owner(session):
    # All session mutations and operator account transitions acquire this
    # singleton lock first, then access session rows in the same transaction.
    return session.scalar(select(LocalOwner).where(LocalOwner.singleton == 1).with_for_update())


def _authenticated(owner, row):
    _require_uuidv7(owner.account_id, "local account ID")
    _require_uuidv7(owner.group_id, "local household ID")
    return AuthenticatedSession(LocalPrincipal(owner.account_id, owner.group_id, owner.username),
                                row.id, row.idle_expires_at, row.absolute_expires_at)


def _invalidate_all(session, owner):
    # Prevent an in-flight password verification from issuing a session
    # against a credential snapshot predating revocation/account changes.
    owner.auth_epoch += 1
    session.execute(delete(LocalSession).where(LocalSession.account_id == owner.account_id))
    session.flush()


def _purge_invalid(session, owner, now):
    session.execute(delete(LocalSession).where(
        LocalSession.account_id == owner.account_id,
        or_(LocalSession.auth_epoch != owner.auth_epoch,
            LocalSession.idle_expires_at <= now,
            LocalSession.absolute_expires_at <= now,
            LocalSession.last_seen_at > now),
    ))


class LocalSessionStore:
    """Only use after request transport, throttling and CSRF are implemented."""

    def __init__(self, engine: Engine, *, environ=None):
        require_local_auth_engine(engine, environ=environ)
        self._engine = engine
        self._identity = LocalIdentityStore(engine, environ=environ)

    def sign_in(self, username: str, password: str) -> IssuedSession:
        # The expensive KDF runs outside the owner lock. Compare its verified
        # epoch and immutable identity again under lock before issuing a token.
        principal, epoch = self._identity._verify_snapshot(username, password)
        token = token_urlsafe(32)
        try:
            with Session(self._engine) as session, session.begin():
                owner = _lock_owner(session)
                if (owner is None or not owner.enabled or owner.account_id != principal.account_id
                        or owner.group_id != principal.group_id or owner.auth_epoch != epoch
                        or owner.username != principal.username):
                    raise InvalidCredentials("Invalid username or password")
                now = _now()
                _purge_invalid(session, owner, now)
                active = session.scalars(select(LocalSession.id).where(
                    LocalSession.account_id == owner.account_id)).all()
                if len(active) >= MAX_ACTIVE_SESSIONS:
                    raise SessionLimitReached("Local session limit reached")
                row = LocalSession(id=uuid7(), account_id=owner.account_id,
                                   token_digest=_digest(token), auth_epoch=owner.auth_epoch,
                                   issued_at=now, last_seen_at=now,
                                   idle_expires_at=now + IDLE_SECONDS,
                                   absolute_expires_at=now + ABSOLUTE_SECONDS)
                session.add(row)
                session.flush()
                return IssuedSession(_authenticated(owner, row), token)
        except SQLAlchemyError:
            raise InventoryAccessUnavailable("Local session store unavailable") from None

    def _current(self, session, token_digest):
        owner = _lock_owner(session)
        if owner is None or not owner.enabled:
            raise InvalidSession("Sign in required")
        row = session.scalar(select(LocalSession).where(
            LocalSession.account_id == owner.account_id,
            LocalSession.token_digest == token_digest,
        ).with_for_update())
        now = _now()
        if (row is None or row.auth_epoch != owner.auth_epoch
                or now < row.last_seen_at or now >= row.idle_expires_at
                or now >= row.absolute_expires_at):
            raise InvalidSession("Sign in required")
        return owner, row, now

    def authenticate(self, token: str) -> AuthenticatedSession:
        digest = _digest(token)
        try:
            with Session(self._engine) as session, session.begin():
                owner, row, now = self._current(session, digest)
                row.last_seen_at = now
                row.idle_expires_at = min(now + IDLE_SECONDS, row.absolute_expires_at)
                session.flush()
                return _authenticated(owner, row)
        except SQLAlchemyError:
            raise InventoryAccessUnavailable("Local session store unavailable") from None

    def sign_out(self, token: str) -> None:
        """Idempotent current-token revocation; no account existence disclosure."""
        try:
            digest = _digest(token)
        except InvalidSession:
            return
        try:
            with Session(self._engine) as session, session.begin():
                owner = _lock_owner(session)
                if owner is not None:
                    session.execute(delete(LocalSession).where(
                        LocalSession.account_id == owner.account_id,
                        LocalSession.token_digest == digest,
                    ))
        except SQLAlchemyError:
            raise InventoryAccessUnavailable("Local session store unavailable") from None

    def sign_out_all(self, token: str) -> None:
        """Require a valid session before revoking every local owner's session."""
        digest = _digest(token)
        try:
            with Session(self._engine) as session, session.begin():
                owner, _, _ = self._current(session, digest)
                _invalidate_all(session, owner)
        except SQLAlchemyError:
            raise InventoryAccessUnavailable("Local session store unavailable") from None


def manage_owner_sessions(engine: Engine, *, enabled: bool | None = None, environ=None) -> None:
    """Operator-only revoke-all or enable/disable; always invalidate sessions.

    Future password reset/change must take the same lock and increment the
    epoch in its transaction. Direct SQL edits are not a supported workflow.
    """
    require_local_auth_engine(engine, environ=environ)
    if enabled is not None and type(enabled) is not bool:
        raise ValueError("Invalid local owner state")
    try:
        with Session(engine) as session, session.begin():
            owner = _lock_owner(session)
            if owner is None:
                raise RuntimeError("Local owner is not provisioned")
            if enabled is not None:
                owner.enabled = enabled
            _invalidate_all(session, owner)
    except SQLAlchemyError:
        raise InventoryAccessUnavailable("Local session store unavailable") from None
