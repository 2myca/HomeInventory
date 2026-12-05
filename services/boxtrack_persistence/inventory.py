"""Domain-oriented read queries, not a generic ORM wrapper."""
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import CatalogueItem, Container, Location, Placement


class InventoryReader:
    """Internal read operations scoped by an already authorized household."""

    def __init__(self, session: Session):
        self._session = session
        self._group = session.info.get("boxtrack_group_id")
        if self._group is None or not session.in_transaction():
            raise ValueError("Inventory requires a scoped transaction")

    def locations(self):
        return self._list(Location)

    def containers(self):
        return self._list(Container)

    def catalogue_items(self):
        return self._list(CatalogueItem)

    def container(self, container_id: UUID):
        self._check_scope()
        return self._session.scalar(select(Container).where(
            Container.group_id == self._group, Container.id == container_id,
        ))

    def container_placements(self, container_id: UUID):
        self._check_scope()
        return list(self._session.scalars(select(Placement).where(
            Placement.group_id == self._group, Placement.container_id == container_id,
        ).order_by(Placement.id)))

    def _check_scope(self):
        if (not self._session.in_transaction()
                or self._session.info.get("boxtrack_group_id") != self._group):
            raise RuntimeError("Inventory transaction is no longer scoped")

    def _list(self, model):
        self._check_scope()
        return list(self._session.scalars(select(model).where(
            model.group_id == self._group,
        ).order_by(model.id)))
