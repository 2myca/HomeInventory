"""Receipt-backed consumption with permanent exact material debit evidence.

Internal unmounted candidate only; existing inventory contracts stay closed.
"""
from collections.abc import Mapping

from sqlalchemy.orm.exc import StaleDataError

from services.boxtrack_persistence.creation_receipts import create_once
from services.boxtrack_persistence.database import _cost_candidate_session
from .activity import append_activity
from .cost_history import record_consumption
from .cost_stock import debit_remaining_cost
from .inventory_reads import _require_uuidv7
from .inventory_updates import UPDATE_PERMISSION, InventoryVersionMismatch, require_expected_version
from .quantities import Quantity
from .write_validation import authorize_write, normalize_idempotency_key


class CostConsumptionService:
    def __init__(self, engine, *, check_access, check_permission):
        if not callable(check_access) or not callable(check_permission):
            raise TypeError("Trusted inventory access and permission checks required")
        self._engine = engine
        self._access = check_access
        self._permission = check_permission

    def consume(self, placement_id, payload, *, account_id, group_id,
                expected_version=None, idempotency_key=None):
        authorize_write(self._access, self._permission, account_id, group_id, UPDATE_PERMISSION)
        _require_uuidv7(placement_id, "placement ID")
        require_expected_version(expected_version)
        if not isinstance(payload, Mapping) or set(payload) != {"quantity"}:
            raise ValueError("Explicit consumption quantity required")
        raw = payload["quantity"]
        if not isinstance(raw, Mapping):
            raise ValueError("Canonical quantity required")
        requested = Quantity.from_wire(raw, expected_unit=raw.get("unit"))
        key = normalize_idempotency_key(idempotency_key)
        if key is None:
            raise ValueError("Receipt key required")
        body = {"placementId": str(placement_id), "expectedVersion": expected_version,
                "quantity": requested.to_wire()}
        try:
            with _cost_candidate_session(self._engine, authorized_group_id=group_id) as session:
                def consume():
                    evidence = debit_remaining_cost(session, group_id=group_id,
                        placement_id=placement_id, expected_version=expected_version, requested=requested)
                    result = record_consumption(session, group_id=group_id,
                                                account_id=account_id, evidence=evidence)
                    append_activity(session, account_id=account_id, kind="contents_changed",
                        subject_type="placement", subject_id=placement_id,
                        details={"operation": "consume", "itemId": result["itemId"],
                                 "lotId": result["lotId"], "quantity": requested.to_wire(),
                                 "remainingQuantity": evidence.remaining.quantity.to_wire(),
                                 "version": evidence.remaining.version})
                    return result
                return create_once(session, account_id=account_id, operation="consumeStockWithCost",
                                   key=key, payload=body, create=consume)
        except StaleDataError:
            raise InventoryVersionMismatch("Inventory version changed") from None
