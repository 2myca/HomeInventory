"""Ordinary inventory read use cases shared by HA and hosted deployments.

The deployment must authenticate the principal before calling this service and
supply a trusted, live access check. There is no default or fallback check.
This is an application interface, not a GroundCore client or permission engine.
"""
from collections.abc import Callable
from contextlib import contextmanager
from uuid import UUID, RFC_4122

from sqlalchemy.engine import Engine

from services.boxtrack_persistence.database import inventory_session
from services.boxtrack_persistence.inventory import InventoryReader, Page, SearchMatch
from services.boxtrack_persistence.models import CatalogueItem, Container, Location, Placement


class InventoryNotFound(LookupError):
    """Missing or not visible; do not distinguish the two at the HTTP boundary."""


class InventoryAccessUnavailable(RuntimeError):
    """The trusted adapter cannot establish current access; no fallback."""


# Arguments: authenticated account ID, requested household ID.
ReadAccessCheck = Callable[[UUID, UUID], bool]


def _uuid(value: UUID | None) -> str | None:
    return str(value) if value is not None else None


def _identity(record):
    return {"id": str(record.id), "groupId": str(record.group_id)}


def _location(row: Location):
    return {**_identity(row), "name": row.name, "parentId": _uuid(row.parent_id)}


def _container(row: Container):
    return {**_identity(row), "number": row.number, "label": row.label,
            "description": row.description, "locationId": _uuid(row.location_id),
            "moveStatus": row.move_status}


def _catalogue_item(row: CatalogueItem):
    return {**_identity(row), "name": row.name, "upc": row.upc,
            "category": row.category}


def _placement(row: Placement):
    return {**_identity(row), "itemId": str(row.item_id),
            "containerId": _uuid(row.container_id), "locationId": _uuid(row.location_id),
            "locationNote": row.location_note, "quantity": row.quantity, "notes": row.notes}


def _search_match(row: SearchMatch):
    return {"item": _catalogue_item(row.item), "placement": _placement(row.placement),
            "container": _container(row.container) if row.container is not None else None}


def _mapped_page(page: Page, mapper) -> Page[dict]:
    # Map while the transaction is alive. Return plain values, not ORM objects.
    return Page(tuple(mapper(row) for row in page.items),
                page.total_count, page.page, page.page_size)


def _require_uuidv7(value: UUID, field: str):
    if not isinstance(value, UUID) or value.version != 7 or value.variant != RFC_4122:
        raise ValueError(f"{field} must be a UUIDv7")


class InventoryReadService:
    """Run each read in its own freshly authorized household transaction."""

    def __init__(self, engine: Engine, *, check_access: ReadAccessCheck):
        if not callable(check_access):
            raise TypeError("A trusted inventory access check is required")
        self._engine = engine
        self._check_access = check_access

    @contextmanager
    def _reader(self, *, account_id: UUID, group_id: UUID):
        _require_uuidv7(account_id, "authenticated account ID")
        _require_uuidv7(group_id, "household ID")
        # Check before obtaining a session, on every operation, including when
        # the group has no rows. Only explicit True permits access. The adapter
        # must raise InventoryAccessUnavailable on a known dependency failure;
        # unexpected exceptions also propagate, never grant access.
        if self._check_access(account_id, group_id) is not True:
            raise InventoryNotFound("Inventory not found")
        with inventory_session(self._engine, authorized_group_id=group_id) as session:
            yield InventoryReader(session)

    def locations(self, *, account_id: UUID, group_id: UUID,
                  page: int = 1, page_size: int = 50) -> Page[dict]:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            return _mapped_page(reader.locations(page=page, page_size=page_size), _location)

    def containers(self, *, account_id: UUID, group_id: UUID,
                   page: int = 1, page_size: int = 50) -> Page[dict]:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            return _mapped_page(reader.containers(page=page, page_size=page_size), _container)

    def catalogue_items(self, *, account_id: UUID, group_id: UUID,
                        page: int = 1, page_size: int = 50) -> Page[dict]:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            return _mapped_page(reader.catalogue_items(page=page, page_size=page_size), _catalogue_item)

    def container(self, container_id: UUID, *, account_id: UUID, group_id: UUID) -> dict:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            _require_uuidv7(container_id, "container ID")
            record = reader.container(container_id)
            if record is None:
                raise InventoryNotFound("Inventory not found")
            return _container(record)

    def container_placements(self, container_id: UUID, *, account_id: UUID,
                             group_id: UUID, page: int = 1, page_size: int = 50) -> Page[dict]:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            _require_uuidv7(container_id, "container ID")
            result = reader.container_placements(container_id, page=page, page_size=page_size)
            if result is None:
                raise InventoryNotFound("Inventory not found")
            return _mapped_page(result, _placement)

    def search(self, query: str, *, account_id: UUID, group_id: UUID,
               page: int = 1, page_size: int = 50) -> Page[dict]:
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            return _mapped_page(reader.search(query, page=page, page_size=page_size), _search_match)
