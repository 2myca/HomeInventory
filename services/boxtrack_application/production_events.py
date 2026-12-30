"""Explicit, atomic exact production over ordinary inventory stock."""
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
from .lock_order import share_types
from .production_recipes import MAX_COMPONENTS
from .production_pages import summary_page
from .stock_details import normalize_stock_details
from .stock_transfers import StockConflict, _require_record
from .stock_quantities import (
    catalogue_basis, require_basis, debit_stock, requested_quantity,
    storage_amount, stored_quantity, receipt_amount,
)
from .quantity_projections import normalized_production_quantity, canonical_production_response
from .write_validation import authorize_write, normalize_idempotency_key, parse_body_uuid


def normalize_completion(payload, *, canonical_quantities=False):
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
        inputs[source] = {"placementId": source, "version": line["version"], "quantity": receipt_amount(requested_quantity(line["quantity"], canonical=canonical_quantities))}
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
        outputs.append({"itemId": str(item), "quantity": receipt_amount(requested_quantity(line["quantity"], canonical=canonical_quantities)),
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
    def input_snapshot(row):
        before = stored_quantity(row.before_quantity, row.quantity_unit)
        taken = stored_quantity(row.quantity, row.quantity_unit)
        return {"placementId": str(row.placement_id), "itemId": str(row.item_id),
                "lotId": optional_id(row.lot_id), "version": row.source_version,
                "quantity": receipt_amount(taken), "beforeQuantity": receipt_amount(before),
                "remainingQuantity": receipt_amount(before.subtract(taken))}
    return {**event_summary(event),
        "inputs": [input_snapshot(row) for row in inputs],
        "outputs": [{"placementId": str(row.placement_id), "itemId": str(row.item_id),
            "lotId": str(row.lot_id), "quantity": receipt_amount(stored_quantity(row.quantity, row.quantity_unit)),
            **row.initial_facts} for row in outputs]}


class ProductionEventService:
    def __init__(self, engine, *, check_access, check_permission, canonical_quantities=False):
        if not callable(check_access) or not callable(check_permission):
            raise TypeError("Trusted access and permission checks required")
        self._engine = engine
        self._access = check_access
        self._permission = check_permission
        if type(canonical_quantities) is not bool:
            raise TypeError("Explicit internal quantity contract required")
        self._canonical_quantities = canonical_quantities

    def _read_transaction(self, group_id):
        return inventory_session(self._engine, authorized_group_id=group_id,
                                 quantity_contract=2 if self._canonical_quantities else 1)

    def _read_scope(self, account_id, group_id):
        _require_uuidv7(account_id, "account ID")
        _require_uuidv7(group_id, "household ID")
        if self._access(account_id, group_id) is not True:
            raise InventoryNotFound("Inventory not found")

    def list(self, *, account_id, group_id, page=1, page_size=50):
        self._read_scope(account_id, group_id)
        with self._read_transaction(group_id) as session:
            statement = select(ProductionEvent).where(ProductionEvent.group_id == group_id).order_by(
                ProductionEvent.occurred_at_ms.desc(), ProductionEvent.id.desc())
            return summary_page(session, statement, event_summary, page, page_size)

    def get(self, event_id, *, account_id, group_id):
        self._read_scope(account_id, group_id)
        _require_uuidv7(event_id, "production event ID")
        with self._read_transaction(group_id) as session:
            event = session.get(ProductionEvent, (group_id, event_id))
            if event is None:
                raise InventoryNotFound("Inventory not found")
            result = event_record(session, group_id, event)
            return canonical_production_response(result) if self._canonical_quantities else result

    def for_output_lot(self, lot_id, *, account_id, group_id):
        """Resolve immediate producer; historical input lot IDs link earlier events."""
        self._read_scope(account_id, group_id)
        _require_uuidv7(lot_id, "lot ID")
        with self._read_transaction(group_id) as session:
            if session.get(StockLot, (group_id, lot_id)) is None:
                raise InventoryNotFound("Inventory not found")
            output = session.get(ProductionOutput, (group_id, lot_id))
            if output is None:
                return None
            result = event_record(session, group_id, session.get(ProductionEvent, (group_id, output.event_id)))
            return canonical_production_response(result) if self._canonical_quantities else result

    def complete(self, payload, *, account_id, group_id, idempotency_key=None):
        for permission in (ADD_PERMISSION, UPDATE_PERMISSION):
            authorize_write(self._access, self._permission, account_id, group_id, permission)
        normalized = normalize_completion(payload, canonical_quantities=self._canonical_quantities)
        key = normalize_idempotency_key(idempotency_key)
        if key is None:
            raise ValueError("Receipt key required")
        try:
            with inventory_session(self._engine, authorized_group_id=group_id,
                                   quantity_contract=2 if self._canonical_quantities else 1) as session:
                def apply():
                    return self._complete(session, account_id, group_id, normalized)
                result = create_once(session, account_id=account_id, operation="completeProduction",
                                     key=key, payload=normalized, create=apply)
                return canonical_production_response(result) if self._canonical_quantities else result
        except StaleDataError:
            raise InventoryVersionMismatch("Inventory version changed") from None

    @staticmethod
    def _complete(session, account_id, group_id, body, *, costing=None):
        # Internal candidate extension only. Neither current contract can
        # supply a costing adapter or enter a cost-marked household.
        if (session.info.get("boxtrack_cost_candidate") is True) != (costing is not None):
            raise RuntimeError("Production requires the matching transaction boundary")
        recipe = body["recipe"]
        recipe_id = UUID(recipe["id"]) if recipe else None
        recipe_version = recipe["version"] if recipe else None
        if recipe and session.get(RecipeRevision, (group_id, recipe_id, recipe_version)) is None:
            raise InventoryNotFound("Inventory not found")
        sources = []
        # Every Type first, of the sources and of the results (lock_order.py).
        used = session.scalars(select(Placement.item_id).where(
            Placement.group_id == group_id, Placement.id.in_([UUID(line["placementId"]) for line in body["inputs"]])))
        share_types(session, group_id, [*used, *(UUID(line["itemId"]) for line in body["outputs"])])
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
            change = debit_stock(source, normalized_production_quantity(line["quantity"]), unit)
            sources.append((source, change))
        for line in body["outputs"]:
            require_basis(catalogue_basis(session, group_id, UUID(line["itemId"])),
                          normalized_production_quantity(line["quantity"]).unit)
            if line["containerId"]:
                _require_record(session, Container, group_id, UUID(line["containerId"]))
            else:
                _require_record(session, Location, group_id, UUID(line["locationId"]))
        event = ProductionEvent(group_id=group_id, id=uuid7(), actor_id=account_id,
            occurred_at_ms=time_ns() // 1_000_000, recipe_id=recipe_id, recipe_version=recipe_version)
        session.add(event)
        session.flush()
        if costing is not None:
            costing.begin(session, event, sources)
        for source, change in sources:
            before, quantity = storage_amount(change.before), storage_amount(change.taken)
            session.add(ProductionInput(group_id=group_id, event_id=event.id,
                placement_id=source.id, item_id=source.item_id, lot_id=source.lot_id,
                source_version=source.version, quantity=quantity, before_quantity=before,
                quantity_unit=change.before.unit))
            if costing is None:
                change.apply(source)
                source.version += 1
                session.flush()
            else:
                costing.debit(session, event, source, change)
            append_activity(session, account_id=account_id, kind="contents_changed",
                subject_type="placement", subject_id=source.id,
                details={"operation": "production_input", "eventId": str(event.id),
                         "itemId": str(source.item_id), "lotId": optional_id(source.lot_id),
                         "quantity": receipt_amount(change.taken), "remainingQuantity": receipt_amount(change.remaining),
                         "version": source.version})
        for line in body["outputs"]:
            _, facts = normalize_stock_details({"action": "createLot",
                **{key: line[key] for key in ("batchCode", "producedOn", "expiresOn")}})
            item_id = UUID(line["itemId"])
            quantity = normalized_production_quantity(line["quantity"])
            lot = StockLot(group_id=group_id, id=uuid7(), item_id=item_id, **facts)
            session.add(lot)
            session.flush()
            placement = Placement(group_id=group_id, id=uuid7(), item_id=item_id, lot_id=lot.id,
                quantity=storage_amount(quantity), quantity_unit=quantity.unit, purpose=line["purpose"],
                container_id=UUID(line["containerId"]) if line["containerId"] else None,
                location_id=UUID(line["locationId"]) if line["locationId"] else None)
            session.add(placement)
            session.flush()
            session.add(ProductionOutput(group_id=group_id, event_id=event.id, lot_id=lot.id,
                placement_id=placement.id, item_id=item_id, quantity=storage_amount(quantity), quantity_unit=quantity.unit,
                initial_facts={key: line[key] for key in (
                    "containerId", "locationId", "purpose", "batchCode", "producedOn", "expiresOn")}))
            if costing is not None:
                session.flush()
                costing.output(session, event, placement, quantity)
            append_activity(session, account_id=account_id, kind="contents_changed",
                subject_type="placement", subject_id=placement.id,
                details={"operation": "production_output", "eventId": str(event.id),
                         "itemId": str(item_id), "lotId": str(lot.id),
                         "quantity": receipt_amount(quantity), "version": placement.version})
        append_activity(session, account_id=account_id, kind="created",
            subject_type="productionEvent", subject_id=event.id,
            details={"inputCount": len(sources), "outputCount": len(body["outputs"])})
        result = event_record(session, group_id, event)
        return result if costing is None else {**result, "materialCosts": costing.finish()}
