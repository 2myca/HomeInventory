"""Small bounded read projections for production; no detail fan-out."""
from sqlalchemy import func, select

from services.boxtrack_persistence.inventory import Page, InventoryReader


def summary_page(session, statement, mapper, page, page_size):
    InventoryReader._validate_page(page, page_size)
    total = session.scalar(select(func.count()).select_from(statement.order_by(None).subquery()))
    offset = (page - 1) * page_size
    if offset >= total:
        return Page((), total, page, page_size)
    rows = session.scalars(statement.offset(offset).limit(page_size)).all()
    return Page(tuple(mapper(row) for row in rows), total, page, page_size)
