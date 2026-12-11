"""Personal workspace display configuration, not an authorization policy."""
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from services.boxtrack_local_auth.models import LocalOwner
from services.boxtrack_persistence.database import inventory_session, _cost_candidate_session
from services.boxtrack_persistence.models import WorkspacePreference
from .inventory_reads import InventoryNotFound, _require_uuidv7


def normalize_preferences(body):
    if not isinstance(body, dict) or set(body) != {"showUpcoming", "disabledWorkspaces"}:
        raise ValueError("Invalid preferences")
    hidden = body["disabledWorkspaces"]
    if (type(body["showUpcoming"]) is not bool or not isinstance(hidden, list)
            or len(hidden) > 32
            or any(not isinstance(value, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,31}", value)
                   or value == "storage" for value in hidden)
            or len(set(hidden)) != len(hidden)):
        raise ValueError("Invalid preferences")
    return {"showUpcoming": body["showUpcoming"], "disabledWorkspaces": hidden.copy()}


class WorkspacePreferenceService:
    def __init__(self, auth_engine, inventory_engine, *, canonical_quantities=False):
        self._auth = auth_engine
        self._inventory = inventory_engine
        if type(canonical_quantities) is not bool:
            raise TypeError("Explicit internal quantity contract required")
        self._canonical_quantities = canonical_quantities

    def _transaction(self, group_id):
        return inventory_session(self._inventory, authorized_group_id=group_id,
                                 quantity_contract=2 if self._canonical_quantities else 1)

    def _run(self, *, account_id, group_id, value=None):
        _require_uuidv7(account_id, "account")
        _require_uuidv7(group_id, "group")
        # Serialize local preference replacements and validate current owner
        # membership. No client supplied account or permission decision.
        with Session(self._auth) as auth, auth.begin():
            owner = auth.scalar(select(LocalOwner.singleton).where(
                LocalOwner.singleton == 1, LocalOwner.enabled.is_(True),
                LocalOwner.account_id == account_id, LocalOwner.group_id == group_id,
            ).with_for_update())
            if owner is None:
                raise InventoryNotFound("Inventory not found")
            with self._transaction(group_id) as session:
                row = session.get(WorkspacePreference, (group_id, account_id))
                if value is not None:
                    if row is None:
                        session.add(WorkspacePreference(group_id=group_id, account_id=account_id,
                                                        preferences=value))
                    else:
                        row.preferences = value
                    return value
                return (normalize_preferences(row.preferences) if row is not None else
                        {"showUpcoming": True, "disabledWorkspaces": []})

    def get(self, **scope):
        return self._run(**scope)

    def save(self, body, **scope):
        return self._run(value=normalize_preferences(body), **scope)


class CostWorkspacePreferenceService(WorkspacePreferenceService):
    """Unmounted candidate; retain the existing enabled local-owner lock."""

    def __init__(self, auth_engine, inventory_engine):
        super().__init__(auth_engine, inventory_engine, canonical_quantities=True)

    def _transaction(self, group_id):
        return _cost_candidate_session(self._inventory, authorized_group_id=group_id)
