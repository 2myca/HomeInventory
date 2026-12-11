"""Locked cost state for the unmounted costing candidate.

No HTTP route, authorization decision, commit, receipt or activation here.
The eventual operation must persist the returned immutable evidence in its
own receipt/history before admitting real cost-bearing writes.
"""
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select

from services.boxtrack_persistence.models import (
    Placement, PlacementCostState, PlacementCostComponent, StockAcquisition,
    ProductionOutput, ProductionCostEvent, ProductionCostOutput,
)
from .inventory_reads import InventoryNotFound, _require_uuidv7
from .inventory_updates import MAX_VERSION, InventoryVersionMismatch, require_expected_version
from .material_cost import ALLOCATION_POLICY, EMPTY_COST, UNKNOWN_COST, MaterialCost, debit_cost
from .quantities import Quantity
from .stock_quantities import StockConflict, catalogue_basis, debit_stock, stored_quantity


@dataclass(frozen=True)
class RemainingCost:
    placement_id: UUID
    item_id: UUID
    lot_id: UUID | None
    version: int
    quantity: Quantity
    cost: MaterialCost
    recorded: bool


@dataclass(frozen=True)
class MaterialDebitEvidence:
    policy: str
    before: RemainingCost
    taken_quantity: Quantity
    taken_cost: MaterialCost
    remaining: RemainingCost


def _require_scope(session, group_id):
    if (session.info.get("boxtrack_group_id") != group_id
            or session.info.get("boxtrack_cost_candidate") is not True
            or not session.in_transaction()):
        raise RuntimeError("Cost requires a scoped candidate transaction")


def _lock_remaining(session, group_id, placement_id):
    _require_scope(session, group_id)
    _require_uuidv7(placement_id, "placement ID")
    # All cost writers must lock the parent first, including when no cost
    # child exists. Refresh an already-loaded ORM row after taking its lock.
    row = session.scalar(select(Placement).where(
        Placement.group_id == group_id, Placement.id == placement_id
    ).with_for_update().execution_options(populate_existing=True))
    if row is None:
        raise InventoryNotFound("Inventory not found")
    if row.asset_id is not None:
        raise StockConflict("Individual asset purchase is separate from material cost")
    unit = catalogue_basis(session, group_id, row.item_id)
    if row.quantity_unit != unit:
        raise StockConflict("Invalid placement quantity basis")
    quantity = stored_quantity(row.quantity, unit)
    acquisition = producer = None
    costed_producer = False
    if row.lot_id is not None:
        acquisition = session.get(StockAcquisition, (group_id, row.lot_id))
        producer = session.get(ProductionOutput, (group_id, row.lot_id))
        if acquisition is not None and producer is not None:
            raise StockConflict("Conflicting material cost origins")
        if acquisition is not None and (acquisition.item_id != row.item_id
                                        or acquisition.quantity_unit != unit):
            raise StockConflict("Invalid acquisition cost origin")
        if producer is not None and (producer.item_id != row.item_id
                                      or producer.quantity_unit != unit):
            raise StockConflict("Invalid production cost origin")
        if producer is not None:
            header = session.get(ProductionCostEvent, (group_id, producer.event_id))
            output = session.get(ProductionCostOutput, (group_id, row.lot_id))
            if (header is None) != (output is None) or (output is not None and output.event_id != producer.event_id):
                raise StockConflict("Incomplete production cost origin")
            costed_producer = header is not None
    state = session.scalar(select(PlacementCostState).where(
        PlacementCostState.group_id == group_id,
        PlacementCostState.placement_id == placement_id
    ).with_for_update().execution_options(populate_existing=True))
    components = session.scalars(select(PlacementCostComponent).where(
        PlacementCostComponent.group_id == group_id,
        PlacementCostComponent.placement_id == placement_id
    ).order_by(PlacementCostComponent.currency).with_for_update()
        .execution_options(populate_existing=True)).all()
    if state is None:
        # Historical uncosted stock is unknown, not free. An explicitly
        # acquired lot must never silently lose a recorded cost state.
        if acquisition is not None or costed_producer or components:
            raise StockConflict("Required material cost state is missing")
        cost = UNKNOWN_COST if quantity.amount > 0 else EMPTY_COST
    else:
        if state.incomplete not in (0, 1):
            raise StockConflict("Invalid cost completeness")
        cost = MaterialCost.from_storage(
            ((part.currency, part.amount) for part in components),
            incomplete=state.incomplete == 1)
        if cost.components and acquisition is None and producer is None:
            raise StockConflict("Known material cost requires a lot origin")
        cost.require_remaining_quantity(quantity)
    return row, state, components, RemainingCost(
        row.id, row.item_id, row.lot_id, row.version, quantity, cost, state is not None)


def locked_remaining_cost(session, *, group_id, placement_id):
    """Return immutable remaining facts; parent and children stay locked."""
    return _lock_remaining(session, group_id, placement_id)[3]


def debit_remaining_cost(session, *, group_id, placement_id, expected_version, requested):
    """Internal debit primitive; quantity and value change atomically.

    No durable history is written here: an eventual receipt-backed service
    must record evidence before committing. No production caller yet.
    """
    require_expected_version(expected_version)
    if not isinstance(requested, Quantity):
        raise ValueError("Canonical Quantity required")
    row, state, components, before = _lock_remaining(session, group_id, placement_id)
    if row.version != expected_version:
        raise InventoryVersionMismatch("Inventory version changed")
    if row.version == MAX_VERSION:
        raise OverflowError("Inventory version exhausted")
    quantity_change = debit_stock(row, requested, before.quantity.unit)
    cost_change = debit_cost(before.cost, quantity_change.before, quantity_change.taken)
    cost_change.remaining.require_remaining_quantity(quantity_change.remaining)
    # Maintain unknown/depleted implicit legacy state if it had no cost
    # record; never invent an acquisition or cost history for old stock.
    if state is not None:
        state.incomplete = int(cost_change.remaining.incomplete)
        desired = dict(cost_change.remaining.storage_components())
        for part in components:
            if part.currency in desired:
                part.amount = desired.pop(part.currency)
            else:
                session.delete(part)
        for currency, amount in desired.items():
            session.add(PlacementCostComponent(group_id=group_id,
                placement_id=placement_id, currency=currency, amount=amount))
    quantity_change.apply(row)
    row.version += 1
    session.flush()
    remaining = RemainingCost(row.id, row.item_id, row.lot_id, row.version,
                              quantity_change.remaining, cost_change.remaining, state is not None)
    return MaterialDebitEvidence(ALLOCATION_POLICY, before, quantity_change.taken,
                                 cost_change.taken, remaining)
