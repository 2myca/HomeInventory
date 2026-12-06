"""Ordinary inventory creation use cases; never mounted as HTTP routes yet."""
from collections.abc import Mapping
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.engine import Engine
from uuid6 import uuid7

from services.boxtrack_persistence.creation_receipts import create_once
from services.boxtrack_persistence.database import inventory_session
from services.boxtrack_persistence.models import CatalogueItem, Container, Location
from services.boxtrack_persistence.container_numbers import allocate_number, NumberSequenceUnavailable
from .inventory_reads import InventoryAccessUnavailable
from .inventory_reads import InventoryNotFound, ReadAccessCheck, _require_uuidv7
from .records import catalogue_record, location_record, container_record
from .write_validation import normalize_text, authorize_write, PermissionCheck, InventoryWriteForbidden

ADD_PERMISSION = "boxtrack.inventory.add"


def _creation_version(result):
    # Receipts written by draft.3 predate versioned writes. Their original
    # creation snapshot represents version 1, never the current row version.
    return {"version": 1, **result}


def _body(payload, fields):
    if not isinstance(payload, Mapping) or set(payload) - fields or "name" not in payload:
        raise ValueError("Invalid creation body")
    return dict(payload)


def _key(key):
    if key is None:
        return None
    if (not isinstance(key, str) or not key.strip() or len(key) > 64
            or any(ord(char) < 32 or ord(char) == 127 for char in key)):
        raise ValueError("Invalid Idempotency-Key")
    return key


class InventoryCreateService:
    """Use a trusted access adapter and distinct live add-permission adapter."""

    def __init__(self, engine: Engine, *, check_access: ReadAccessCheck,
                 check_permission: PermissionCheck):
        if not callable(check_access) or not callable(check_permission):
            raise TypeError("Trusted inventory access and permission checks are required")
        self._engine = engine
        self._check_access = check_access
        self._check_permission = check_permission

    def _authorize(self, account_id, group_id):
        authorize_write(self._check_access, self._check_permission, account_id, group_id,
                        ADD_PERMISSION)

    def create_location(self, payload: Mapping, *, account_id: UUID, group_id: UUID,
                        idempotency_key: str | None = None) -> dict:
        self._authorize(account_id, group_id)
        payload = _body(payload, {"name", "parentId"})
        name = normalize_text(payload["name"], "name", 200)
        parent = payload.get("parentId")
        if parent is not None:
            if not isinstance(parent, str):
                raise ValueError("parentId must be a UUIDv7 string")
            try:
                parent = UUID(parent)
            except ValueError:
                raise ValueError("parentId must be a UUIDv7 string") from None
            _require_uuidv7(parent, "parentId")
        key = _key(idempotency_key)
        normalized = {"name": name, "parentId": str(parent) if parent is not None else None}
        with inventory_session(self._engine, authorized_group_id=group_id) as session:
            def create():
                if parent is not None:
                    found = session.scalar(select(Location.id).where(
                        Location.group_id == group_id, Location.id == parent
                    ).with_for_update())
                    if found is None:
                        raise InventoryNotFound("Inventory not found")
                record = Location(group_id=group_id, id=uuid7(), name=name, parent_id=parent)
                session.add(record)
                session.flush()
                return location_record(record)

            result = create_once(session, account_id=account_id, operation="createLocation",
                                 key=key, payload=normalized, create=create)
            return _creation_version(result)

    def create_catalogue_item(self, payload: Mapping, *, account_id: UUID, group_id: UUID,
                              idempotency_key: str | None = None) -> dict:
        self._authorize(account_id, group_id)
        payload = _body(payload, {"name", "upc", "category"})
        name = normalize_text(payload["name"], "name", 200)
        upc = normalize_text(payload.get("upc"), "upc", 64, optional=True)
        category = normalize_text(payload.get("category"), "category", 200, optional=True)
        key = _key(idempotency_key)
        normalized = {"name": name, "upc": upc, "category": category}
        with inventory_session(self._engine, authorized_group_id=group_id) as session:
            def create():
                record = CatalogueItem(group_id=group_id, id=uuid7(), name=name,
                                       upc=upc, category=category)
                session.add(record)
                session.flush()
                return catalogue_record(record)

            result = create_once(session, account_id=account_id, operation="createCatalogueItem",
                                 key=key, payload=normalized, create=create)
            return _creation_version(result)

    def create_container(self, payload: Mapping, *, account_id: UUID, group_id: UUID,
                         idempotency_key: str | None = None) -> dict:
        self._authorize(account_id, group_id)
        if not isinstance(payload, Mapping) or set(payload) - {"label", "description", "locationId"}:
            raise ValueError("Invalid container creation body")
        label = normalize_text(payload.get("label"), "label", 200, optional=True)
        description = normalize_text(payload.get("description"), "description", 2000, optional=True)
        location = payload.get("locationId")
        if location is not None:
            if not isinstance(location, str):
                raise ValueError("locationId must be a UUIDv7 string")
            try:
                location = UUID(location)
            except ValueError:
                raise ValueError("locationId must be a UUIDv7 string") from None
            _require_uuidv7(location, "locationId")
        key = _key(idempotency_key)
        normalized = {"label": label, "description": description,
                      "locationId": str(location) if location is not None else None}
        try:
            with inventory_session(self._engine, authorized_group_id=group_id) as session:
                def create():
                    if location is not None:
                        found = session.scalar(select(Location.id).where(
                            Location.group_id == group_id, Location.id == location,
                        ).with_for_update())
                        if found is None:
                            raise InventoryNotFound("Inventory not found")
                    number = allocate_number(session)
                    record = Container(group_id=group_id, id=uuid7(), number=number,
                                       label=label, description=description, location_id=location)
                    session.add(record)
                    session.flush()
                    return container_record(record)

                return create_once(session, account_id=account_id, operation="createContainer",
                                   key=key, payload=normalized, create=create)
        except NumberSequenceUnavailable:
            raise InventoryAccessUnavailable("Container numbering unavailable") from None
