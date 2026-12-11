"""Unmounted actual production costing on the existing production transaction."""
from collections.abc import Mapping

from sqlalchemy.orm.exc import StaleDataError

from services.boxtrack_persistence.creation_receipts import create_once
from services.boxtrack_persistence.database import _cost_candidate_session
from services.boxtrack_persistence.models import (
    MaterialCostOperation, MaterialCostDebit, ProductionCostEvent, ProductionCostOutput,
    PlacementCostState, PlacementCostComponent,
)
from .cost_history import cost_snapshot, debit_snapshot
from .cost_stock import locked_remaining_cost, debit_remaining_cost, _require_scope
from .inventory_creates import ADD_PERMISSION
from .inventory_updates import UPDATE_PERMISSION, InventoryVersionMismatch
from .material_cost import (
    ALLOCATION_POLICY, UNKNOWN_COST, allocate_output_costs, combine_costs, debit_cost,
)
from .production_events import normalize_completion, ProductionEventService
from .quantity_projections import canonical_production_response
from .stock_quantities import StockConflict
from .write_validation import authorize_write, normalize_idempotency_key


def normalize_cost_completion(payload):
    if not isinstance(payload, Mapping) or set(payload) != {"recipe", "inputs", "outputs", "outputWeights"}:
        raise ValueError("Explicit production quantities and reviewed weights required")
    body = normalize_completion({key: payload[key] for key in ("recipe", "inputs", "outputs")},
                                canonical_quantities=True)
    weights = payload["outputWeights"]
    if not isinstance(weights, list) or len(weights) != len(body["outputs"]):
        raise ValueError("One reviewed weight per output required")
    # Validate the same bounds and types even if all input costs are unknown.
    allocate_output_costs(UNKNOWN_COST, weights)
    return {**body, "outputWeights": list(weights)}


class _ProductionCosting:
    """One transaction-local adapter; all input locks precede mutations."""

    def __init__(self, group, weights):
        self.group = group
        self.weights = tuple(weights)
        self.planned = {}
        self.inputs = []
        self.outputs = []

    def begin(self, session, event, sources):
        _require_scope(session, self.group)
        for source, change in sources:
            balance = locked_remaining_cost(session, group_id=self.group, placement_id=source.id)
            if balance.quantity != change.before or balance.version != source.version:
                raise StockConflict("Production source changed")
            allocation = debit_cost(balance.cost, change.before, change.taken)
            self.planned[source.id] = (balance, allocation)
        self.total = combine_costs([allocation.taken for _, allocation in self.planned.values()])
        self.allocations = allocate_output_costs(self.total, self.weights)
        session.add(MaterialCostOperation(group_id=self.group, id=event.id, actor_id=event.actor_id,
            kind="production", policy=ALLOCATION_POLICY, occurred_at_ms=event.occurred_at_ms))
        session.flush()
        session.add(ProductionCostEvent(group_id=self.group, event_id=event.id,
                                        total_cost=cost_snapshot(self.total)))
        session.flush()

    def debit(self, session, event, source, change):
        balance, allocation = self.planned[source.id]
        evidence = debit_remaining_cost(session, group_id=self.group, placement_id=source.id,
            expected_version=balance.version, requested=change.taken)
        if (evidence.before != balance or evidence.taken_cost != allocation.taken
                or evidence.remaining.cost != allocation.remaining):
            raise StockConflict("Production cost changed")
        snapshot = debit_snapshot(evidence)
        session.add(MaterialCostDebit(group_id=self.group, operation_id=event.id,
            placement_id=balance.placement_id, item_id=balance.item_id, lot_id=balance.lot_id,
            source_version=balance.version, remaining_version=evidence.remaining.version,
            snapshot=snapshot))
        session.flush()
        self.inputs.append({"placementId": str(balance.placement_id),
                            "sourceVersion": balance.version, "version": evidence.remaining.version,
                            **snapshot})

    def output(self, session, event, placement, quantity):
        ordinal = len(self.outputs)
        cost = self.allocations[ordinal]
        cost.require_remaining_quantity(quantity)
        snapshot = cost_snapshot(cost)
        session.add(ProductionCostOutput(group_id=self.group, event_id=event.id,
            lot_id=placement.lot_id, ordinal=ordinal, weight=self.weights[ordinal], initial_cost=snapshot))
        session.add(PlacementCostState(group_id=self.group, placement_id=placement.id,
                                       incomplete=int(cost.incomplete)))
        session.flush()
        for currency, amount in cost.storage_components():
            session.add(PlacementCostComponent(group_id=self.group, placement_id=placement.id,
                                               currency=currency, amount=amount))
        session.flush()
        self.outputs.append({"lotId": str(placement.lot_id), "placementId": str(placement.id),
                             "ordinal": ordinal, "weight": self.weights[ordinal],
                             "quantity": quantity.to_wire(), "cost": snapshot})

    def finish(self):
        if len(self.inputs) != len(self.planned) or len(self.outputs) != len(self.weights):
            raise RuntimeError("Incomplete production costing")
        return {"policy": ALLOCATION_POLICY, "total": cost_snapshot(self.total),
                "inputs": self.inputs, "outputs": self.outputs}


class CostProductionService:
    def __init__(self, engine, *, check_access, check_permission):
        if not callable(check_access) or not callable(check_permission):
            raise TypeError("Trusted inventory access and permission checks required")
        self._engine = engine
        self._access = check_access
        self._permission = check_permission

    def complete(self, payload, *, account_id, group_id, idempotency_key=None):
        for permission in (ADD_PERMISSION, UPDATE_PERMISSION):
            authorize_write(self._access, self._permission, account_id, group_id, permission)
        body = normalize_cost_completion(payload)
        key = normalize_idempotency_key(idempotency_key)
        if key is None:
            raise ValueError("Receipt key required")
        try:
            with _cost_candidate_session(self._engine, authorized_group_id=group_id) as session:
                result = create_once(session, account_id=account_id, operation="completeProductionWithCost",
                    key=key, payload=body, create=lambda: ProductionEventService._complete(
                        session, account_id, group_id, body,
                        costing=_ProductionCosting(group_id, body["outputWeights"])))
                return canonical_production_response(result)
        except StaleDataError:
            raise InventoryVersionMismatch("Inventory version changed") from None
