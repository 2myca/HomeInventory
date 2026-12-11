"""Append-only, scoped material debit evidence for internal candidate services.

The caller owns authorization, transaction and receipt. No public reader
or update/delete operation is supplied. Historical snapshots are not
reconstructed from current stock or purchase prices.
"""
from time import time_ns

from uuid6 import uuid7

from services.boxtrack_persistence.models import MaterialCostOperation, MaterialCostDebit, MaterialCostDestination
from .cost_stock import MaterialDebitEvidence, _require_scope
from .inventory_reads import _require_uuidv7
from .material_cost import ALLOCATION_POLICY, debit_cost


def cost_snapshot(cost):
    return {"incomplete": cost.incomplete,
            "components": [{"currency": currency, "amount": format(amount, "f")}
                           for currency, amount in cost.storage_components()]}


def debit_snapshot(evidence):
    if not isinstance(evidence, MaterialDebitEvidence) or evidence.policy != ALLOCATION_POLICY:
        raise ValueError("Recognized debit evidence required")
    before, remaining = evidence.before, evidence.remaining
    if ((before.placement_id, before.item_id, before.lot_id, before.recorded)
            != (remaining.placement_id, remaining.item_id, remaining.lot_id, remaining.recorded)
            or remaining.version != before.version + 1
            or before.quantity.subtract(evidence.taken_quantity) != remaining.quantity):
        raise ValueError("Inconsistent material debit evidence")
    expected = debit_cost(before.cost, before.quantity, evidence.taken_quantity)
    if expected.taken != evidence.taken_cost or expected.remaining != remaining.cost:
        raise ValueError("Material debit does not match allocation policy")
    return {
        "before": {"quantity": before.quantity.to_wire(), "cost": cost_snapshot(before.cost),
                   "recorded": before.recorded},
        "taken": {"quantity": evidence.taken_quantity.to_wire(),
                  "cost": cost_snapshot(evidence.taken_cost)},
        "remaining": {"quantity": remaining.quantity.to_wire(),
                      "cost": cost_snapshot(remaining.cost), "recorded": remaining.recorded},
    }


def _record_debit(session, *, group_id, account_id, evidence, kind):
    _require_scope(session, group_id)
    _require_uuidv7(account_id, "authenticated account ID")
    snapshot = debit_snapshot(evidence)
    before, remaining = evidence.before, evidence.remaining
    operation = MaterialCostOperation(group_id=group_id, id=uuid7(), actor_id=account_id,
        kind=kind, policy=evidence.policy, occurred_at_ms=time_ns() // 1_000_000)
    session.add(operation)
    session.flush()
    session.add(MaterialCostDebit(group_id=group_id, operation_id=operation.id,
        placement_id=before.placement_id, item_id=before.item_id, lot_id=before.lot_id,
        source_version=before.version, remaining_version=remaining.version, snapshot=snapshot))
    session.flush()
    return {"operationId": str(operation.id), "kind": operation.kind, "policy": operation.policy,
            "placementId": str(before.placement_id), "itemId": str(before.item_id),
            "lotId": str(before.lot_id) if before.lot_id is not None else None,
            "sourceVersion": before.version, "version": remaining.version, **snapshot}


def record_consumption(session, *, group_id, account_id, evidence):
    return _record_debit(session, group_id=group_id, account_id=account_id,
                         evidence=evidence, kind="consume")


def record_movement(session, *, group_id, account_id, evidence, kind, origin,
                    target, destination):
    """For a full move, debit remainder is at the origin, not the live row."""
    if kind not in ("transfer", "allocate"):
        raise ValueError("Recognized movement kind required")
    before = evidence.before
    if (destination.item_id != before.item_id or destination.lot_id != before.lot_id
            or destination.quantity != evidence.taken_quantity
            or destination.cost != evidence.taken_cost or destination.recorded != before.recorded):
        raise ValueError("Destination does not conserve moved stock and cost")
    full = evidence.remaining.quantity.amount == 0
    if full:
        if (destination.placement_id != before.placement_id
                or destination.version != evidence.remaining.version):
            raise ValueError("Full movement must preserve placement identity")
    elif destination.placement_id == before.placement_id or destination.version != 1:
        raise ValueError("Partial movement requires a fresh destination")
    result = _record_debit(session, group_id=group_id, account_id=account_id,
                           evidence=evidence, kind=kind)
    snapshot = {
        "origin": origin, "target": target, "full": full,
        "destination": {"placementId": str(destination.placement_id),
                        "version": destination.version, "quantity": destination.quantity.to_wire(),
                        "cost": cost_snapshot(destination.cost), "recorded": destination.recorded},
    }
    from uuid import UUID
    session.add(MaterialCostDestination(group_id=group_id, operation_id=UUID(result["operationId"]),
        source_placement_id=before.placement_id, placement_id=destination.placement_id,
        placement_version=destination.version, snapshot=snapshot))
    session.flush()
    return {**result, **snapshot}
