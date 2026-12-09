"""Ordinary inventory creation use cases; never mounted as HTTP routes yet."""
from collections.abc import Mapping
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.engine import Engine
from uuid6 import uuid7

from services.boxtrack_persistence.creation_receipts import create_once
from services.boxtrack_persistence.database import inventory_session
from services.boxtrack_persistence.models import CatalogueItem, Container, Location, WarrantyPolicy
from services.boxtrack_persistence.container_numbers import allocate_number, NumberSequenceUnavailable
from .inventory_reads import InventoryAccessUnavailable
from .inventory_reads import InventoryNotFound, ReadAccessCheck, _require_uuidv7
from .records import catalogue_record, location_record, container_record, container_snapshot, CONTAINER_DETAIL_FIELDS
from .write_validation import normalize_text, authorize_write, PermissionCheck, InventoryWriteForbidden, normalize_idempotency_key, normalize_container_details

from .activity import append_activity, optional_id
from .quantities import CANONICAL
from services.boxtrack_persistence.database import QuantityContractRequired
from .warranty_policy import POLICY_FIELDS, normalize_warranty_policy, warranty_policy_record

ADD_PERMISSION = "boxtrack.inventory.add"


def _creation_version(result):
    # Older creation receipts predate versioned writes. Their original
    # creation snapshot represents version 1, never the current row version.
    return {"version": 1, **result}


def _body(payload, fields):
    if not isinstance(payload, Mapping) or set(payload) - fields or "name" not in payload:
        raise ValueError("Invalid creation body")
    return dict(payload)


class InventoryCreateService:
    """Use a trusted access adapter and distinct live add-permission adapter."""

    def __init__(self, engine: Engine, *, check_access: ReadAccessCheck,
                 check_permission: PermissionCheck, canonical_quantities: bool = False):
        if not callable(check_access) or not callable(check_permission):
            raise TypeError("Trusted inventory access and permission checks are required")
        self._engine = engine
        self._check_access = check_access
        self._check_permission = check_permission
        if type(canonical_quantities) is not bool:
            raise TypeError("Explicit internal quantity contract required")
        self._canonical_quantities = canonical_quantities

    def _authorize(self, account_id, group_id):
        authorize_write(self._check_access, self._check_permission, account_id, group_id,
                        ADD_PERMISSION)

    def create_warranty_policy(self, payload: Mapping, *, account_id: UUID, group_id: UUID,
                               idempotency_key: str | None = None) -> dict:
        self._authorize(account_id, group_id)
        normalized = normalize_warranty_policy(payload)
        key = normalize_idempotency_key(idempotency_key)
        with inventory_session(self._engine, authorized_group_id=group_id,
                               quantity_contract=2 if self._canonical_quantities else 1) as session:
            def create():
                record = WarrantyPolicy(group_id=group_id, id=uuid7(),
                    **{attr: normalized[wire] for wire, attr in POLICY_FIELDS.items()})
                session.add(record)
                session.flush()
                append_activity(session, account_id=account_id, kind="created",
                                subject_type="warrantyPolicy", subject_id=record.id,
                                details={"version": record.version})
                return warranty_policy_record(record)
            return create_once(session, account_id=account_id, operation="createWarrantyPolicy",
                               key=key, payload=normalized, create=create)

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
        key = normalize_idempotency_key(idempotency_key)
        normalized = {"name": name, "parentId": str(parent) if parent is not None else None}
        with inventory_session(self._engine, authorized_group_id=group_id,
                               quantity_contract=2 if self._canonical_quantities else 1) as session:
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
                append_activity(session, account_id=account_id, kind="created",
                                subject_type="location", subject_id=record.id,
                                details={"version": record.version, "parentId": optional_id(parent)})
                return location_record(record)

            result = create_once(session, account_id=account_id, operation="createLocation",
                                 key=key, payload=normalized, create=create)
            return _creation_version(result)

    def create_catalogue_item(self, payload: Mapping, *, account_id: UUID, group_id: UUID,
                              idempotency_key: str | None = None) -> dict:
        self._authorize(account_id, group_id)
        fields = {"name", "upc", "category"}
        if self._canonical_quantities:
            fields.add("quantityUnit")
        payload = _body(payload, fields)
        unit = payload.get("quantityUnit") if self._canonical_quantities else "count"
        if type(unit) is not str or unit not in CANONICAL:
            raise ValueError("Explicit canonical quantity unit required")
        name = normalize_text(payload["name"], "name", 200)
        upc = normalize_text(payload.get("upc"), "upc", 64, optional=True)
        category = normalize_text(payload.get("category"), "category", 200, optional=True)
        key = normalize_idempotency_key(idempotency_key)
        normalized = {"name": name, "upc": upc, "category": category}
        if self._canonical_quantities and key is None:
            raise ValueError("Receipt key required")
        if unit != "count":
            normalized["quantityUnit"] = unit
        with inventory_session(self._engine, authorized_group_id=group_id,
                               quantity_contract=2 if self._canonical_quantities else 1) as session:
            if unit != "count" and not session.info.get("boxtrack_measured_mode"):
                raise QuantityContractRequired("Measured inventory is not activated")
            def create():
                record = CatalogueItem(group_id=group_id, id=uuid7(), name=name,
                                       upc=upc, category=category, quantity_unit=unit,
                                       measured_contract=2 if unit != "count" else None)
                session.add(record)
                session.flush()
                append_activity(session, account_id=account_id, kind="created",
                                subject_type="catalogueItem", subject_id=record.id,
                                details={"version": record.version})
                result = catalogue_record(record)
                return {**result, "quantityUnit": unit} if unit != "count" else result

            result = create_once(session, account_id=account_id, operation="createCatalogueItem",
                                 key=key, payload=normalized, create=create)
            result = _creation_version(result)
            return {**result, "quantityUnit": unit} if self._canonical_quantities else result

    def create_container(self, payload: Mapping, *, account_id: UUID, group_id: UUID,
                         idempotency_key: str | None = None) -> dict:
        self._authorize(account_id, group_id)
        if not isinstance(payload, Mapping) or set(payload) - ({"label", "description", "locationId"} | set(CONTAINER_DETAIL_FIELDS)):
            raise ValueError("Invalid container creation body")
        details = normalize_container_details(payload)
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
        key = normalize_idempotency_key(idempotency_key)
        normalized = {"label": label, "description": description,
                      "locationId": str(location) if location is not None else None}
        # Preserve the original fingerprint when new details are absent/null.
        normalized.update({wire: details[attr] for wire, attr in CONTAINER_DETAIL_FIELDS.items()
                           if details.get(attr) is not None})
        try:
            with inventory_session(self._engine, authorized_group_id=group_id,
                               quantity_contract=2 if self._canonical_quantities else 1) as session:
                def create():
                    if location is not None:
                        found = session.scalar(select(Location.id).where(
                            Location.group_id == group_id, Location.id == location,
                        ).with_for_update())
                        if found is None:
                            raise InventoryNotFound("Inventory not found")
                    number = allocate_number(session)
                    record = Container(group_id=group_id, id=uuid7(), number=number,
                                       label=label, description=description, location_id=location, **details)
                    session.add(record)
                    session.flush()
                    append_activity(session, account_id=account_id, kind="created",
                                    subject_type="container", subject_id=record.id,
                                    details={"version": record.version, "locationId": optional_id(location)})
                    return container_record(record)

                result = create_once(session, account_id=account_id, operation="createContainer",
                                     key=key, payload=normalized, create=create)
                return container_snapshot(result)
        except NumberSequenceUnavailable:
            raise InventoryAccessUnavailable("Container numbering unavailable") from None
