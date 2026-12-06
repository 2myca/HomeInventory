"""Version-checked metadata updates; not mounted as HTTP endpoints."""
from collections.abc import Mapping
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm.exc import StaleDataError

from services.boxtrack_persistence.database import inventory_session
from services.boxtrack_persistence.models import CatalogueItem, Location
from .inventory_reads import InventoryNotFound, ReadAccessCheck, _require_uuidv7
from .records import catalogue_record, location_record
from .write_validation import PermissionCheck, authorize_write, normalize_text

UPDATE_PERMISSION = "boxtrack.inventory.update"
MAX_VERSION = 2_147_483_647


class InventoryPreconditionRequired(ValueError):
    """The caller must supply a resource version."""


class InventoryVersionMismatch(ValueError):
    """The resource changed since the caller read it."""


def require_expected_version(expected_version):
    if expected_version is None:
        raise InventoryPreconditionRequired("A current version is required")
    if type(expected_version) is not int or not 1 <= expected_version <= MAX_VERSION:
        raise ValueError("Version must be a positive integer")


class InventoryUpdateService:
    """Shared update use cases with mandatory live access and permission checks."""

    def __init__(self, engine: Engine, *, check_access: ReadAccessCheck,
                 check_permission: PermissionCheck):
        if not callable(check_access) or not callable(check_permission):
            raise TypeError("Trusted inventory access and permission checks are required")
        self._engine = engine
        self._check_access = check_access
        self._check_permission = check_permission

    def _authorize(self, account_id, group_id, record_id, expected_version):
        authorize_write(self._check_access, self._check_permission, account_id, group_id,
                        UPDATE_PERMISSION)
        _require_uuidv7(record_id, "resource ID")
        require_expected_version(expected_version)

    def update_location(self, location_id: UUID, payload: Mapping, *, account_id: UUID,
                        group_id: UUID, expected_version: int | None = None) -> dict:
        self._authorize(account_id, group_id, location_id, expected_version)
        if not isinstance(payload, Mapping) or set(payload) != {"name"}:
            raise ValueError("Location update requires only name")
        fields = {"name": normalize_text(payload["name"], "name", 200)}
        return self._update(Location, location_id, group_id, expected_version, fields, location_record)

    def update_catalogue_item(self, item_id: UUID, payload: Mapping, *, account_id: UUID,
                              group_id: UUID, expected_version: int | None = None) -> dict:
        self._authorize(account_id, group_id, item_id, expected_version)
        if not isinstance(payload, Mapping) or not payload or set(payload) - {"name", "upc", "category"}:
            raise ValueError("Invalid catalogue update body")
        fields = {}
        for name, limit in (("name", 200), ("upc", 64), ("category", 200)):
            if name in payload:
                fields[name] = normalize_text(payload[name], name, limit, optional=name != "name")
        return self._update(CatalogueItem, item_id, group_id, expected_version, fields, catalogue_record)

    def _update(self, model, record_id, group_id, expected_version, fields, mapper):
        try:
            with inventory_session(self._engine, authorized_group_id=group_id) as session:
                record = session.scalar(select(model).where(
                    model.group_id == group_id, model.id == record_id,
                ))
                if record is None:
                    raise InventoryNotFound("Inventory not found")
                if record.version != expected_version:
                    raise InventoryVersionMismatch("Inventory version changed")
                if record.version == MAX_VERSION:
                    raise OverflowError("Inventory version exhausted")
                for field, value in fields.items():
                    setattr(record, field, value)
                # Explicitly advance even for a no-op PATCH. SQLAlchemy's
                # version_id_col includes the old version in the UPDATE
                # predicate and raises StaleDataError if a competing edit won.
                record.version += 1
                session.flush()
                return mapper(record)
        except StaleDataError:
            raise InventoryVersionMismatch("Inventory version changed") from None
