"""Personal packing history, not a stock balance or an undo authorization."""
from datetime import datetime, timezone
from time import time_ns

from sqlalchemy import and_, func, select, text
from uuid6 import uuid7

from services.boxtrack_persistence.inventory import Page
from services.boxtrack_persistence.models import CatalogueItem, PackingAddition, PackingContinuation
from .inventory_reads import InventoryNotFound
from .stock_quantities import receipt_amount, stored_quantity


def lock_active_packing(session, group_id, account_id):
    return session.scalar(select(PackingContinuation).where(
        PackingContinuation.group_id == group_id,
        PackingContinuation.account_id == account_id,
    ).with_for_update())


def scope_history(session, account_id):
    if session.get_bind().dialect.name == "postgresql":
        session.execute(text("SELECT set_config('boxtrack.packing_account_id', :account, true)"),
                        {"account": str(account_id)})


def record_addition(session, *, group_id, account_id, session_id, container_id,
                    item_id, quantity, kind, result, source_before=None, quantity_unit="count"):
    """Called once inside create_once's fresh-write callback; never on replay."""
    scope_history(session, account_id)
    name = session.scalar(select(CatalogueItem.name).where(
        CatalogueItem.group_id == group_id, CatalogueItem.id == item_id))
    if name is None:
        raise InventoryNotFound("Inventory not found")
    addition = PackingAddition(group_id=group_id, id=uuid7(),
        account_id=account_id, session_id=session_id, container_id=container_id,
        item_id=item_id, item_name=name, kind=kind, quantity=quantity, quantity_unit=quantity_unit,
        measured_contract=2 if quantity_unit != "count" else None,
        occurred_at_ms=time_ns() // 1_000_000, source_before=source_before,
        result=result)
    session.add(addition)
    session.flush()
    return addition


def timestamp(ms):
    seconds, milliseconds = divmod(ms, 1000)
    occurred = datetime.fromtimestamp(seconds, tz=timezone.utc).replace(microsecond=milliseconds * 1000)
    return occurred.isoformat(timespec='milliseconds').replace('+00:00', 'Z')


def list_additions(session, *, group_id, account_id, session_id, page, page_size, canonical_quantities=False):
    if type(page) is not int or page < 1 or type(page_size) is not int or not 1 <= page_size <= 200:
        raise ValueError("Invalid page")
    scope_history(session, account_id)
    predicate = (PackingAddition.group_id == group_id,
                 PackingAddition.account_id == account_id,
                 PackingAddition.session_id == session_id)
    count = session.scalar(select(func.count()).select_from(PackingAddition).where(*predicate))
    offset = (page - 1) * page_size
    if offset >= count:
        return Page((), count, page, page_size)
    # Select only the minimized projection, not the internal receipt snapshots.
    # containerId is the addition's box: destination for acquire/transfer,
    # source for transfer_out. itemCategory is the item's current category.
    rows = session.execute(select(PackingAddition.id, PackingAddition.kind,
        PackingAddition.item_id, PackingAddition.item_name, PackingAddition.quantity, PackingAddition.quantity_unit,
        PackingAddition.occurred_at_ms, PackingAddition.undone_at_ms, PackingAddition.container_id,
        CatalogueItem.category).outerjoin(CatalogueItem, and_(
            CatalogueItem.group_id == PackingAddition.group_id, CatalogueItem.id == PackingAddition.item_id))
        .where(*predicate)
        .order_by(PackingAddition.occurred_at_ms.desc(), PackingAddition.id.desc())
        .offset(offset).limit(page_size))
    def project(row):
        quantity = stored_quantity(row.quantity, row.quantity_unit)
        return {"id": str(row.id), "kind": row.kind, "itemId": str(row.item_id),
                "itemName": row.item_name, "quantity": quantity.to_wire() if canonical_quantities else receipt_amount(quantity),
                "occurredAt": timestamp(row.occurred_at_ms),
                "undoneAt": timestamp(row.undone_at_ms) if row.undone_at_ms is not None else None,
                "containerId": str(row.container_id), "itemCategory": row.category}
    return Page(tuple(project(row) for row in rows), count, page, page_size)
