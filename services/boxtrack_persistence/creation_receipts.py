"""Small domain-specific replay store using SQLAlchemy's native upsert APIs.

The caller owns the transaction. A receipt is claimed before a mutation,
and the response and domain change commit together. Transfer uses the
same mechanism with an operation-specific fingerprint. No external
lock, cache, commit or retry loop lives here.
"""
import hashlib
import json
from time import time
from collections.abc import Callable
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.orm import Session

from .models import CreationReceipt

REPLAY_SECONDS = 24 * 60 * 60


class CreationConflict(ValueError):
    """A live scoped key already has a different normalized payload."""


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def create_once(session: Session, *, account_id: UUID, operation: str,
                key: str | None, payload: dict, create: Callable[[], dict]) -> dict:
    """Return the original mutation result on an authorized retry."""
    group_id = session.info.get("boxtrack_group_id")
    if group_id is None or not session.in_transaction():
        raise RuntimeError("Creation requires a scoped transaction")
    if key is None:
        return create()
    identity = {
        "group_id": group_id, "account_id": account_id,
        "operation": operation, "key_digest": _digest(key),
    }
    fingerprint = _digest(json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True))
    table = CreationReceipt.__table__
    values = {**identity, "payload_digest": fingerprint, "expires_at": 0, "response": None}
    dialect = session.get_bind().dialect.name
    if dialect == "postgresql":
        claim = postgres_insert(table).values(**values).on_conflict_do_nothing(
            index_elements=list(table.primary_key.columns))
    elif dialect in ("mysql", "mariadb"):
        # No-op duplicate update acquires the existing row's exclusive lock.
        # The only unique key is the scoped primary key; no INSERT IGNORE.
        claim = mysql_insert(table).values(**values).on_duplicate_key_update(
            key_digest=table.c.key_digest)
    else:
        raise RuntimeError("Unsupported replay database dialect")
    session.execute(claim)
    receipt = session.scalar(
        select(CreationReceipt).filter_by(**identity).with_for_update()
    )
    if receipt is None:
        raise RuntimeError("Creation receipt claim was lost")
    now = int(time())
    if receipt.response is not None and receipt.expires_at > now:
        if receipt.payload_digest != fingerprint:
            raise CreationConflict("Idempotency key already used for different input")
        return receipt.response
    # A new claim or expired receipt; a failure rolls back both changes.
    result = create()
    receipt.payload_digest = fingerprint
    receipt.response = result
    receipt.expires_at = int(time()) + REPLAY_SECONDS
    session.flush()
    return result
