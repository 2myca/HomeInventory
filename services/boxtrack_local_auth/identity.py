"""Local credential verification and live inventory policy, with no HTTP routes."""
from dataclasses import dataclass
import re
from secrets import token_urlsafe
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from uuid6 import uuid7
from werkzeug.security import check_password_hash, generate_password_hash

from services.boxtrack_application.inventory_reads import InventoryAccessUnavailable, _require_uuidv7
from services.boxtrack_persistence.currencies import require_currency
from services.boxtrack_persistence.database import inventory_session
from services.boxtrack_persistence.household_settings import initialize_default_currency
from .database import require_local_auth_engine
from .models import LocalOwner

# Werkzeug implements the KDF; benchmark on actual HA hardware before activation.
PASSWORD_METHOD = "scrypt:32768:8:3"
# household.manage is for everything that only the household owner may do: settings today
# (#251), later also workspaces, members and billing. GroundCore's registration does not
# have it yet, so a hosted caller never gets it.
# instance.manage is for what concerns every household of the installation: global settings
# (#274). Here the one owner was created by whoever operates the server, so it is the same
# person. Where households share a server it must never follow from household.manage.
OWNER_PERMISSIONS = frozenset({"boxtrack.inventory.add", "boxtrack.inventory.update", "boxtrack.household.manage",
                               "boxtrack.instance.manage"})
_USERNAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}", re.ASCII)


class InvalidCredentials(ValueError):
    """A deliberately uniform sign-in failure."""


class AlreadyProvisioned(RuntimeError):
    """Bootstrap cannot replace an existing local owner."""


@dataclass(frozen=True)
class LocalPrincipal:
    account_id: UUID
    group_id: UUID
    username: str


def normalize_username(value):
    if not isinstance(value, str) or not value.isascii() or len(value) > 64:
        raise ValueError("Invalid username")
    value = value.strip().lower()
    if not _USERNAME.fullmatch(value):
        raise ValueError("Invalid username")
    return value


def validate_password(value):
    # No composition rules, truncation, case-folding, or whitespace trimming.
    if not isinstance(value, str) or not 15 <= len(value) <= 128 or "\x00" in value:
        raise ValueError("Password must contain 15 to 128 characters")
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise ValueError("Invalid password characters") from None
    return value


def _store_first_currency(inventory_engine, group_id, currency):
    try:
        with inventory_session(inventory_engine, authorized_group_id=group_id) as session:
            initialize_default_currency(session, currency)
    except SQLAlchemyError:
        raise InventoryAccessUnavailable("Inventory database unavailable") from None


def bootstrap_owner(engine: Engine, *, group_id: UUID, username: str, password: str,
                    environ=None, currency: str | None = None,
                    inventory_engine: Engine | None = None) -> LocalPrincipal:
    """Operator-only initialization, not self-registration or account recovery.

    `currency` is the household's first default currency (#251). It is stored in
    the inventory database, so it needs `inventory_engine`. Without it nothing is
    stored there, and the household has CAD, or what a restored export says.

    The two databases cannot commit together. The currency is saved first and the
    owner last: if either fails there is no owner, and running it again is safe.
    """
    require_local_auth_engine(engine, environ=environ)
    _require_uuidv7(group_id, "verified local household ID")
    if currency is not None:
        require_currency(currency)
        if (inventory_engine is None or inventory_engine.url.drivername != "mariadb+pymysql"
                or inventory_engine.url.database != "boxtrack_inventory"):
            raise ValueError("A default currency requires the separate MariaDB inventory database")
    username = normalize_username(username)
    password_hash = generate_password_hash(validate_password(password), method=PASSWORD_METHOD)
    account_id = uuid7()
    try:
        with Session(engine) as session, session.begin():
            if session.get(LocalOwner, 1) is not None:
                raise AlreadyProvisioned("Local owner already exists")
            session.add(LocalOwner(singleton=1, account_id=account_id, group_id=group_id,
                                   username=username, password_hash=password_hash, enabled=True))
            session.flush()
            if currency is not None:
                _store_first_currency(inventory_engine, group_id, currency)
    except IntegrityError as error:
        # A competing operator bootstrap can win the singleton PK race.
        if getattr(error.orig, "args", (None,))[0] == 1062:
            raise AlreadyProvisioned("Local owner already exists") from None
        raise InventoryAccessUnavailable("Local identity store unavailable") from None
    except SQLAlchemyError:
        raise InventoryAccessUnavailable("Local identity store unavailable") from None
    return LocalPrincipal(account_id, group_id, username)


class LocalIdentityStore:
    """Trusted HA-only adapter. The caller must authenticate before inventory calls.

    Password verification is not a session manager. Never expose it directly
    to unthrottled public requests; the future HTTP composition owns sessions,
    rate limits, CSRF, and transport security.
    """

    def __init__(self, engine: Engine, *, environ=None):
        require_local_auth_engine(engine, environ=environ)
        self._engine = engine
        # Perform a real KDF even when the account is absent or disabled.
        self._dummy_hash = generate_password_hash(token_urlsafe(32), method=PASSWORD_METHOD)

    def verify_credentials(self, username: str, password: str) -> LocalPrincipal:
        principal, _ = self._verify_snapshot(username, password)
        return principal

    def _verify_snapshot(self, username: str, password: str) -> tuple[LocalPrincipal, int]:
        """Return the verified identity and credential epoch for safe session issuance."""
        try:
            username = normalize_username(username)
            password = validate_password(password)
        except ValueError:
            raise InvalidCredentials("Invalid username or password") from None
        try:
            with Session(self._engine) as session:
                owner = session.get(LocalOwner, 1)
                eligible = owner is not None and owner.enabled and owner.username == username
                password_hash = owner.password_hash if eligible else self._dummy_hash
                matched = check_password_hash(password_hash, password)
                if not eligible or not matched:
                    raise InvalidCredentials("Invalid username or password")
                _require_uuidv7(owner.account_id, "local account ID")
                _require_uuidv7(owner.group_id, "local household ID")
                return LocalPrincipal(owner.account_id, owner.group_id, owner.username), owner.auth_epoch
        except SQLAlchemyError:
            raise InventoryAccessUnavailable("Local identity store unavailable") from None

    def check_access(self, account_id: UUID, group_id: UUID) -> bool:
        """Live local owner membership; no role translation from GroundCore."""
        _require_uuidv7(account_id, "authenticated local account ID")
        _require_uuidv7(group_id, "selected local household ID")
        try:
            with Session(self._engine) as session:
                return session.scalar(select(LocalOwner.singleton).where(
                    LocalOwner.singleton == 1, LocalOwner.enabled.is_(True),
                    LocalOwner.account_id == account_id, LocalOwner.group_id == group_id,
                )) is not None
        except SQLAlchemyError:
            raise InventoryAccessUnavailable("Local identity store unavailable") from None

    def display_names(self, account_ids) -> dict:
        """Household-visible names for packing state (#215): the local owner's username.

        Unknown or disabled accounts are omitted (the read shows null).
        """
        try:
            with Session(self._engine) as session:
                owner = session.scalar(select(LocalOwner).where(
                    LocalOwner.singleton == 1, LocalOwner.enabled.is_(True)))
        except SQLAlchemyError:
            raise InventoryAccessUnavailable("Local identity store unavailable") from None
        if owner is None or owner.account_id not in account_ids:
            return {}
        return {owner.account_id: owner.username}

    def check_permission(self, account_id: UUID, group_id: UUID, permission: str) -> bool:
        # No default grants for future capabilities or private inventory.
        return permission in OWNER_PERMISSIONS and self.check_access(account_id, group_id)
