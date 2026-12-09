"""Explicit, atomic whole-count production over ordinary inventory stock."""
from collections.abc import Mapping
from datetime import datetime, timezone
from time import time_ns
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm.exc import StaleDataError
from uuid6 import uuid7

from services.boxtrack_persistence.creation_receipts import create_once
from services.boxtrack_persistence.database import inventory_session
from services.boxtrack_persistence.models import (
    CatalogueItem, Container, Location, Placement, StockLot, RecipeRevision,
    ProductionEvent, ProductionInput, ProductionOutput,
)
from .activity import append_activity, optional_id
from .inventory_creates import ADD_PERMISSION
from .inventory_reads import InventoryNotFound, _require_uuidv7
from .inventory_updates import UPDATE_PERMISSION, MAX_VERSION, InventoryVersionMismatch, require_expected_version
from .production_recipes import MAX_COMPONENTS
from .production_pages import summary_page
from .stock_details import normalize_stock_details
from .stock_transfers import StockConflict, _quantity, _require_record
from .stock_quantities import catalogue_basis, require_basis, debit_stock, requested_quantity
from .write_validation import authorize_write, normalize_idempotency_key, parse_body_uuid


def normalize_completion(payload):
    """Complete actual quantities, no inferred output, destination or recipe scaling."""
    if not isinstance(payload, Mapping) or set(payload) != {"recipe", "inputs", "outputs"}:
        raise ValueError("Explicit production inputs and outputs required")
    recipe = payload["recipe"]
    if recipe is not None:
        if not isinstance(recipe, Mapping) or set(recipe) != {"id", "version"}:
            raise ValueError("Exact recipe revision required")
        require_expected_version(recipe["version"])
        recipe = {"id": str(parse_body_uuid(recipe["id"], "recipe ID")), "version": recipe["version"]}
    for key in ("inputs", "outputs"):
        if not isinstance(payload[key], list) or not 1 <= len(payload[key]) <= MAX_COMPONENTS:
            raise ValueError("Production requires bounded nonempty inputs and outputs")
    inputs = {}
    for line in payload["inputs"]:
        if not isinstance(line, Mapping) or set(line) != {"placementId", "version", "quantity"}:
            raise ValueError("Exact source, version and quantity required")
        source = str(parse_body_uuid(line["placementId"], "placement ID"))
        if source in inputs:
            raise ValueError("Repeated source placement")
        require_expected_version(line["version"])
        inputs[source] = {"placementId": source, "version": line["version"], "quantity": _quantity(line["quantity"])}
    outputs = []
    for line in payload["outputs"]:
        fields = {"itemId", "quantity", "containerId", "locationId", "purpose",
                  "batchCode", "producedOn", "expiresOn"}
        if not isinstance(line, Mapping) or set(line) != fields:
            raise ValueError("Explicit output stock, destination, purpose and batch facts required")
        item = parse_body_uuid(line["itemId"], "item ID")
        container = line["containerId"]
        location = line["locationId"]
        if (container is None) == (location is None):
            raise ValueError("Select exactly one output destination")
        container = parse_body_uuid(container, "container ID") if container is not None else None
        location = parse_body_uuid(location, "location ID") if location is not None else None
        if line["purpose"] not in (None, "household", "sale"):
            raise ValueError("Invalid purpose")
        _, lot = normalize_stock_details({"action": "createLot",
            **{key: line[key] for key in ("batchCode", "producedOn", "expiresOn")}})
        if lot["produced_on"] is None:
            raise ValueError("Actual production date required")
        outputs.append({"itemId": str(item), "quantity": _quantity(line["quantity"]),
            "containerId": optional_id(container), "locationId": optional_id(location),
            "purpose": line["purpose"], "batchCode": lot["batch_code"],
            "producedOn": lot["produced_on"].isoformat(),
            "expiresOn": lot["expires_on"].isoformat() if lot["expires_on"] else None})
    # Source locks are taken in canonical ID order. Output order is explicit;
    # repeated product lines create separate, explicitly selected lots.
    return {"recipe": recipe, "inputs": [inputs[key] for key in sorted(inputs)], "outputs": outputs}


def event_summary(event):
    seconds, millis = divmod(event.occurred_at_ms, 1000)
    occurred = datetime.fromtimestamp(seconds, tz=timezone.utc).replace(microsecond=millis * 1000)
    return {"id": str(event.id), "occurredAt": occurred.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "recipe": None if event.recipe_id is None else {"id": str(event.recipe_id), "version": event.recipe_version}}


def event_record(session, group_id, event):
    inputs = session.scalars(select(ProductionInput).where(
        ProductionInput.group_id == group_id, ProductionInput.event_id == event.id
    ).order_by(ProductionInput.placement_id)).all()
    outputs = session.scalars(select(ProductionOutput).where(
        ProductionOutput.group_id == group_id, ProductionOutput.event_id == event.id
    ).order_by(ProductionOutput.lot_id)).all()
    return {**event_summary(event),
        "inputs": [{"placementId": str(row.placement_id), "itemId": str(row.item_id),
            "lotId": optional_id(row.lot_id), "version": row.source_version,
            "quantity": row.quantity, "beforeQuantity": row.before_quantity,
            "remainingQuantity": row.before_quantity - row.quantity} for row in inputs],
        "outputs": [{"placementId": str(row.placement_id), "itemId": str(row.item_id),
            "lotId": str(row.lot_id), "quantity": row.quantity, **row.initial_facts} for row in outputs]}


class ProductionEventService:
    def __init__(self, engine, *, check_access, check_permission):
        if not callable(check_access) or not callable(check_permission):
            raise TypeError("Trusted access and permission checks required")
        self._engine = engine
        self._access = check_access
        self._permission = check_permission

    def _read_scope(self, account_id, group_id):
        _require_uuidv7(account_id, "account ID")
        _require_uuidv7(group_id, "household ID")
        if self._access(account_id, group_id) is not True:
            raise InventoryNotFound("Inventory not found")

    def list(self, *, account_id, group_id, page=1, page_size=50):
        self._read_scope(account_id, group_id)
        with inventory_session(self._engine, authorized_group_id=group_id) as session:
            statement = select(ProductionEvent).where(ProductionEvent.group_id == group_id).order_by(
                ProductionEvent.occurred_at_ms.desc(), ProductionEvent.id.desc())
            return summary_page(session, statement, event_summary, page, page_size)

    def get(self, event_id, *, account_id, group_id):
        self._read_scope(account_id, group_id)
        _require_uuidv7(event_id, "production event ID")
        with inventory_session(self._engine, authorized_group_id=group_id) as session:
            event = session.get(ProductionEvent, (group_id, event_id))
            if event is None:
                raise InventoryNotFound("Inventory not found")
            return event_record(session, group_id, event)

    def for_output_lot(self, lot_id, *, account_id, group_id):
        """Resolve immediate producer; historical input lot IDs link earlier events."""
        self._read_scope(account_id, group_id)
        _require_uuidv7(lot_id, "lot ID")
        with inventory_session(self._engine, authorized_group_id=group_id) as session:
            if session.get(StockLot, (group_id, lot_id)) is None:
                raise InventoryNotFound("Inventory not found")
            output = session.get(ProductionOutput, (group_id, lot_id))
            if output is None:
                return None
            return event_record(session, group_id, session.get(ProductionEvent, (group_id, output.event_id)))

    def complete(self, payload, *, account_id, group_id, idempotency_key=None):
        for permission in (ADD_PERMISSION, UPDATE_PERMISSION):
            authorize_write(self._access, self._permission, account_id, group_id, permission)
        normalized = normalize_completion(payload)
        key = normalize_idempotency_key(idempotency_key)
        if key is None:
            raise ValueError("Receipt key required")
        try:
            with inventory_session(self._engine, authorized_group_id=group_id) as session:
                def apply():
                    return self._complete(session, account_id, group_id, normalized)
                return create_once(session, account_id=account_id, operation="completeProduction",
                                   key=key, payload=normalized, create=apply)
        except StaleDataError:
            raise InventoryVersionMismatch("Inventory version changed") from None

    @staticmethod
    def _complete(session, account_id, group_id, body):
        recipe = body["recipe"]
        recipe_id = UUID(recipe["id"]) if recipe else None
        recipe_version = recipe["version"] if recipe else None
        if recipe and session.get(RecipeRevision, (group_id, recipe_id, recipe_version)) is None:
            raise InventoryNotFound("Inventory not found")
        sources = []
        # Lock every source before applying any decrement; a concurrent
        # completion or move must observe the incremented placement version.
        for line in body["inputs"]:
            source = session.scalar(select(Placement).where(
                Placement.group_id == group_id, Placement.id == UUID(line["placementId"])
            ).with_for_update())
            if source is None:
                raise InventoryNotFound("Inventory not found")
            if source.version != line["version"]:
                raise InventoryVersionMismatch("Inventory version changed")
            if source.version == MAX_VERSION:
                raise OverflowError("Inventory version exhausted")
            if source.asset_id is not None:
                raise StockConflict("Individually tracked assets require separate retirement")
            unit = catalogue_basis(session, group_id, source.item_id)
            change = debit_stock(source, requested_quantity(line["quantity"]), unit)
            sources.append((source, change))
        for line in body["outputs"]:
            require_basis(catalogue_basis(session, group_id, UUID(line["itemId"])), "count")
            if line["containerId"]:
                _require_record(session, Container, group_id, UUID(line["containerId"]))
            else:
                _require_record(session, Location, group_id, UUID(line["locationId"]))
        event = ProductionEvent(group_id=group_id, id=uuid7(), actor_id=account_id,
            occurred_at_ms=time_ns() // 1_000_000, recipe_id=recipe_id, recipe_version=recipe_version)
        session.add(event)
        session.flush()
        for source, change in sources:
            before, quantity = int(change.before.amount), int(change.taken.amount)
            session.add(ProductionInput(group_id=group_id, event_id=event.id,
                placement_id=source.id, item_id=source.item_id, lot_id=source.lot_id,
                source_version=source.version, quantity=quantity, before_quantity=before, quantity_unit="count"))
            change.apply(source)
            source.version += 1
            session.flush()
            append_activity(session, account_id=account_id, kind="contents_changed",
                subject_type="placement", subject_id=source.id,
                details={"operation": "production_input", "eventId": str(event.id),
                         "itemId": str(source.item_id), "lotId": optional_id(source.lot_id),
                         "quantity": quantity, "remainingQuantity": source.quantity, "version": source.version})
        for line in body["outputs"]:
            _, facts = normalize_stock_details({"action": "createLot",
                **{key: line[key] for key in ("batchCode", "producedOn", "expiresOn")}})
            item_id = UUID(line["itemId"])
            lot = StockLot(group_id=group_id, id=uuid7(), item_id=item_id, **facts)
            session.add(lot)
            session.flush()
            placement = Placement(group_id=group_id, id=uuid7(), item_id=item_id, lot_id=lot.id,
                quantity=line["quantity"], purpose=line["purpose"],
                container_id=UUID(line["containerId"]) if line["containerId"] else None,
                location_id=UUID(line["locationId"]) if line["locationId"] else None)
            session.add(placement)
            session.flush()
            session.add(ProductionOutput(group_id=group_id, event_id=event.id, lot_id=lot.id,
                placement_id=placement.id, item_id=item_id, quantity=placement.quantity, quantity_unit="count",
                initial_facts={key: line[key] for key in (
                    "containerId", "locationId", "purpose", "batchCode", "producedOn", "expiresOn")}))
            append_activity(session, account_id=account_id, kind="contents_changed",
                subject_type="placement", subject_id=placement.id,
                details={"operation": "production_output", "eventId": str(event.id),
                         "itemId": str(item_id), "lotId": str(lot.id),
                         "quantity": placement.quantity, "version": placement.version})
        append_activity(session, account_id=account_id, kind="created",
            subject_type="productionEvent", subject_id=event.id,
            details={"inputCount": len(sources), "outputCount": len(body["outputs"])})
        return event_record(session, group_id, event)
