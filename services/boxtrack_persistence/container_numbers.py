"""Transactional per-household allocation of immutable printed box numbers."""
from sqlalchemy import func, select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.orm import Session

from .models import Container, ContainerNumberSequence

MAX_BOX_NUMBER = 2_147_483_647


class NumberSequenceUnavailable(RuntimeError):
    """A trusted provisioning step has not established the historical floor."""


class NumberSequenceExhausted(ValueError):
    """The household has used the representable printed-number range."""


def _scope(session: Session):
    group = session.info.get("boxtrack_group_id")
    if group is None or not session.in_transaction():
        raise RuntimeError("Number allocation requires a scoped transaction")
    return group


def _locked_sequence(session, group):
    return session.scalar(select(ContainerNumberSequence).where(
        ContainerNumberSequence.group_id == group,
    ).with_for_update())


def initialize_number_sequence(session: Session, *, historical_next_number: int) -> int:
    """Trusted provisioning/import only; never invoke from a user request.

    For a verified new household use 1. For a migration use the captured
    legacy AUTO_INCREMENT plus reconciliation of all previously issued
    labels. Caller must exclude other import writers and freeze the source.
    Repeated initialization can only raise the floor.
    """
    group = _scope(session)
    if (type(historical_next_number) is not int
            or not 1 <= historical_next_number <= MAX_BOX_NUMBER + 1):
        raise ValueError("A verified historical next number is required")
    table = ContainerNumberSequence.__table__
    values = {"group_id": group, "next_number": historical_next_number}
    dialect = session.get_bind().dialect.name
    if dialect == "postgresql":
        statement = postgres_insert(table).values(**values).on_conflict_do_nothing(
            index_elements=[table.c.group_id])
    elif dialect in ("mysql", "mariadb"):
        statement = mysql_insert(table).values(**values).on_duplicate_key_update(
            next_number=table.c.next_number)
    else:
        raise RuntimeError("Unsupported number allocator dialect")
    session.execute(statement)
    sequence = _locked_sequence(session, group)
    if sequence is None:
        raise NumberSequenceUnavailable("Container numbering unavailable")
    # Check current rows in addition to the verified historical floor.
    # This is not a substitute for the source's sequence/export evidence.
    highest = session.scalar(select(func.max(Container.number)).where(Container.group_id == group))
    sequence.next_number = max(sequence.next_number, historical_next_number, (highest or 0) + 1)
    session.flush()
    return sequence.next_number


def allocate_number(session: Session) -> int:
    """Allocate inside the same transaction as container and replay receipt."""
    group = _scope(session)
    sequence = _locked_sequence(session, group)
    if sequence is None:
        raise NumberSequenceUnavailable("Container numbering unavailable")
    if sequence.next_number > MAX_BOX_NUMBER:
        raise NumberSequenceExhausted("Container number range exhausted")
    number = sequence.next_number
    sequence.next_number += 1
    session.flush()
    return number
