"""Personal packing navigation, not a stock mutation or verification."""
from sqlalchemy import select
from sqlalchemy.orm import Session
from uuid6 import uuid7

from services.boxtrack_local_auth.models import LocalOwner
from services.boxtrack_persistence.database import inventory_session, _cost_candidate_session
from services.boxtrack_persistence.models import Container, PackingContinuation
from .inventory_reads import InventoryNotFound, _require_uuidv7
from .records import container_record
from .stock_transfers import StockConflict
from .packing_history import lock_active_packing, list_additions


class PackingContinuationService:
    def __init__(self, auth_engine, inventory_engine, *, canonical_quantities=False):
        self._auth = auth_engine
        self._inventory = inventory_engine
        if type(canonical_quantities) is not bool:
            raise TypeError("Explicit internal quantity contract required")
        self._canonical_quantities = canonical_quantities

    def _transaction(self, group_id):
        return inventory_session(self._inventory, authorized_group_id=group_id,
                                 quantity_contract=2 if self._canonical_quantities else 1)

    def _run(self, *, account_id, group_id, action=None, history=None):
        _require_uuidv7(account_id, "account")
        _require_uuidv7(group_id, "group")
        with Session(self._auth) as auth, auth.begin():
            owner = auth.scalar(select(LocalOwner.singleton).where(
                LocalOwner.singleton == 1, LocalOwner.enabled.is_(True),
                LocalOwner.account_id == account_id, LocalOwner.group_id == group_id,
            ).with_for_update())
            if owner is None:
                raise InventoryNotFound("Inventory not found")
            with self._transaction(group_id) as session:
                row = lock_active_packing(session, group_id, account_id)
                if history is not None:
                    session_id, page, page_size = history
                    if row is None or row.session_id != session_id:
                        raise InventoryNotFound('Inventory not found')
                    return list_additions(session, group_id=group_id, account_id=account_id,
                                          session_id=session_id, page=page, page_size=page_size,
                                          canonical_quantities=self._canonical_quantities)
                if action is not None:
                    target, expected = action
                    if expected != (row.session_id if row else None):
                        raise StockConflict("Packing continuation changed")
                    if target is None:
                        if row is not None:
                            session.delete(row)
                        return {"box": None, "sessionId": None}
                    box = session.get(Container, (group_id, target))
                    if box is None:
                        raise InventoryNotFound("Inventory not found")
                    if row is None:
                        row = PackingContinuation(group_id=group_id, account_id=account_id,
                                                  session_id=uuid7(), container_id=target)
                        session.add(row)
                    elif row.container_id != target:
                        row.container_id = target
                        row.session_id = uuid7()
                if row is None:
                    return {"box": None, "sessionId": None}
                box = session.get(Container, (group_id, row.container_id))
                if box is None:
                    return {"box": None, "sessionId": None}
                return {"box": container_record(box), "sessionId": str(row.session_id)}

    def additions(self, session_id, *, page=1, page_size=50, **scope):
        _require_uuidv7(session_id, 'packing session')
        return self._run(history=(session_id, page, page_size), **scope)

    def get(self, **scope):
        return self._run(**scope)

    def set(self, target, expected, **scope):
        if target is not None:
            _require_uuidv7(target, "container")
        if expected is not None:
            _require_uuidv7(expected, "session")
        return self._run(action=(target, expected), **scope)



class CostPackingContinuationService(PackingContinuationService):
    """Unmounted candidate retaining the existing enabled local-owner lock.

    Personal target navigation and minimized history only. Monetary
    snapshots remain separate and are not exposed by additions().
    """

    def __init__(self, auth_engine, inventory_engine):
        super().__init__(auth_engine, inventory_engine, canonical_quantities=True)

    def _transaction(self, group_id):
        return _cost_candidate_session(self._inventory, authorized_group_id=group_id)
