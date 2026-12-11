"""Append-only, scoped material debit evidence for internal candidate services.

The caller owns authorization, transaction and receipt. No public reader
or update/delete operation is supplied. Historical snapshots are not
reconstructed from current stock or purchase prices.
"""
from time import time_ns

from uuid6 import uuid7

from services.boxtrack_persistence.models import MaterialCostOperation, MaterialCostDebit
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


def record_consumption(session, *, group_id, account_id, evidence):
    _require_scope(session, group_id)
    _require_uuidv7(account_id, "authenticated account ID")
    snapshot = debit_snapshot(evidence)
    before, remaining = evidence.before, evidence.remaining
    operation = MaterialCostOperation(group_id=group_id, id=uuid7(), actor_id=account_id,
        kind="consume", policy=evidence.policy, occurred_at_ms=time_ns() // 1_000_000)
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
