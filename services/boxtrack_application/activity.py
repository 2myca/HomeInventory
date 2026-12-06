"""Explicit transactional domain history; never log request bodies or credentials."""
from datetime import datetime, timezone
from time import time_ns
from uuid import UUID

from sqlalchemy.orm import Session
from uuid6 import uuid7

from services.boxtrack_persistence.models import InventoryActivity


def append_activity(session: Session, *, account_id: UUID, kind: str,
                    subject_type: str, subject_id: UUID, details: dict) -> InventoryActivity:
    """Called only by an authorized mutation inside its transaction.

    Details are explicitly constructed by each use case. Do not include
    names, notes, request payloads, token/session data or replay keys.
    This is domain history, not a generic logging or event-bus interface.
    """
    group_id = session.info.get("boxtrack_group_id")
    if group_id is None or not session.in_transaction():
        raise RuntimeError("Activity requires a scoped transaction")
    row = InventoryActivity(
        group_id=group_id, id=uuid7(), actor_id=account_id, kind=kind,
        subject_type=subject_type, subject_id=subject_id,
        occurred_at_ms=time_ns() // 1_000_000, details=details,
    )
    session.add(row)
    session.flush()
    return row


def activity_record(row: InventoryActivity) -> dict:
    """Map a committed history snapshot without resolving external identities."""
    seconds, milliseconds = divmod(row.occurred_at_ms, 1000)
    occurred = datetime.fromtimestamp(seconds, tz=timezone.utc).replace(
        microsecond=milliseconds * 1000)
    return {"id": str(row.id), "groupId": str(row.group_id),
            "actorId": str(row.actor_id), "kind": row.kind,
            "subjectType": row.subject_type, "subjectId": str(row.subject_id),
            "occurredAt": occurred.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "details": row.details}


def optional_id(value):
    return str(value) if value is not None else None
