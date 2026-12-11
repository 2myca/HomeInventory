"""Local personal navigation state; no implicit inventory events."""
from time import time_ns

from sqlalchemy import select, delete
from sqlalchemy.orm import Session

from services.boxtrack_local_auth.models import LocalOwner
from services.boxtrack_persistence.database import inventory_session, _cost_candidate_session
from services.boxtrack_persistence.models import RecentView, Container, Location, CatalogueItem
from .inventory_reads import InventoryNotFound, _require_uuidv7
from .records import container_record, location_record, catalogue_record
from .quantity_projections import canonical_catalogue

KINDS = {
    "container": (Container, container_record, "boxes"),
    "location": (Location, location_record, "locations"),
    "catalogue": (CatalogueItem, catalogue_record, "items"),
}
LIMIT = 3


class RecentViewService:
    """Local owner lock serializes pruning across browser sessions.

    Both engines are the explicit isolated local composition. No hosted
    access, no credentials copied into the inventory store.
    """

    def __init__(self, auth_engine, inventory_engine, *, canonical_quantities=False):
        self._auth = auth_engine
        self._inventory = inventory_engine
        if type(canonical_quantities) is not bool:
            raise TypeError("Explicit internal quantity contract required")
        self._canonical_quantities = canonical_quantities

    def _transaction(self, group_id):
        return inventory_session(self._inventory, authorized_group_id=group_id,
                                 quantity_contract=2 if self._canonical_quantities else 1)

    def _run(self, account_id, group_id, action=None):
        _require_uuidv7(account_id, "account")
        _require_uuidv7(group_id, "group")
        with Session(self._auth) as auth, auth.begin():
            owner = auth.scalar(select(LocalOwner).where(
                LocalOwner.singleton == 1, LocalOwner.enabled.is_(True),
                LocalOwner.account_id == account_id, LocalOwner.group_id == group_id,
            ).with_for_update())
            if owner is None:
                raise InventoryNotFound("Inventory not found")
            with self._transaction(group_id) as session:
                if action is not None:
                    kind, resource_id = action
                    model = KINDS[kind][0]
                    if session.get(model, (group_id, resource_id)) is None:
                        raise InventoryNotFound("Inventory not found")
                    key = (group_id, account_id, kind, resource_id)
                    current = session.get(RecentView, key)
                    # Monotonic even for same-millisecond clicks or clock adjustment.
                    previous = session.scalar(select(RecentView.viewed_at_ms).where(
                        RecentView.group_id == group_id, RecentView.account_id == account_id,
                        RecentView.kind == kind,
                    ).order_by(RecentView.viewed_at_ms.desc()).limit(1))
                    stamp = max(time_ns() // 1_000_000, (previous or 0) + 1)
                    if current is None:
                        session.add(RecentView(group_id=group_id, account_id=account_id,
                                               kind=kind, resource_id=resource_id, viewed_at_ms=stamp))
                    else:
                        current.viewed_at_ms = stamp
                    session.flush()
                    stale = select(RecentView.resource_id).where(
                        RecentView.group_id == group_id, RecentView.account_id == account_id,
                        RecentView.kind == kind,
                    ).order_by(RecentView.viewed_at_ms.desc(), RecentView.resource_id.desc()).offset(LIMIT)
                    for resource in session.scalars(stale).all():
                        session.execute(delete(RecentView).where(
                            RecentView.group_id == group_id, RecentView.account_id == account_id,
                            RecentView.kind == kind, RecentView.resource_id == resource,
                        ))
                result = {}
                for kind, (model, mapper, name) in KINDS.items():
                    rows = session.scalars(select(model).join(RecentView, (
                        (RecentView.group_id == model.group_id) &
                        (RecentView.resource_id == model.id)
                    )).where(
                        RecentView.group_id == group_id, RecentView.account_id == account_id,
                        RecentView.kind == kind,
                    ).order_by(RecentView.viewed_at_ms.desc(), RecentView.resource_id.desc()).limit(LIMIT))
                    if kind == "catalogue" and self._canonical_quantities:
                        mapper = canonical_catalogue
                    result[name] = [mapper(row) for row in rows]
                return result

    def get(self, *, account_id, group_id):
        return self._run(account_id, group_id)

    def record(self, kind, resource_id, *, account_id, group_id):
        if kind not in KINDS:
            raise ValueError("Unknown recent view kind")
        _require_uuidv7(resource_id, "resource")
        return self._run(account_id, group_id, (kind, resource_id))


class CostRecentViewService(RecentViewService):
    """Unmounted candidate; retain the existing enabled local-owner lock."""

    def __init__(self, auth_engine, inventory_engine):
        super().__init__(auth_engine, inventory_engine, canonical_quantities=True)

    def _transaction(self, group_id):
        return _cost_candidate_session(self._inventory, authorized_group_id=group_id)
