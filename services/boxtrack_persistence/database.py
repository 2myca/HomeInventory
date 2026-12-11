"""Small SQLAlchemy configuration and request transaction boundary."""
from contextlib import contextmanager
from uuid import UUID, RFC_4122

from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import Engine, URL, make_url
from sqlalchemy.orm import Session

from .models import SCHEMA, QuantityContractGate, QuantityHouseholdMode, CostHouseholdMode


class QuantityAdmissionUnavailable(RuntimeError):
    """The persistent compatibility barrier cannot be established."""


class QuantityContractRequired(QuantityAdmissionUnavailable):
    """The household requires a newer inventory contract."""


def _locked_contract_modes(session, group_id):
    # The singleton is a shared transaction lock, not a process cache. Any
    # future offline administrative mode change must take an exclusive lock
    # here before touching a household marker. Only explicitly opted-in
    # internal canonical stock services may admit the known v2 marker.
    gate = session.scalar(select(QuantityContractGate.singleton).where(
        QuantityContractGate.singleton == 1).with_for_update(read=True))
    if gate != 1:
        raise QuantityAdmissionUnavailable("Quantity contract gate unavailable")
    minimum = session.scalar(select(QuantityHouseholdMode.minimum_contract).where(
        QuantityHouseholdMode.group_id == group_id).with_for_update(read=True))
    cost_mode = session.scalar(select(CostHouseholdMode.minimum_contract).where(
        CostHouseholdMode.group_id == group_id).with_for_update(read=True))
    return minimum, cost_mode


def require_quantity_contract(session, group_id, contract):
    minimum, cost_mode = _locked_contract_modes(session, group_id)
    if (minimum is not None and (minimum != 2 or contract != 2)) or cost_mode is not None:
        raise QuantityContractRequired("Inventory client upgrade required")
    return minimum == 2


def make_engine(url: str | URL) -> Engine:
    """Only supported drivers; caller supplies connection and TLS configuration."""
    parsed = make_url(url)
    if parsed.drivername not in ("postgresql+psycopg", "mariadb+pymysql"):
        raise ValueError("Unsupported BoxTrack database dialect/driver")
    if parsed.drivername == "mariadb+pymysql" and parsed.database != SCHEMA:
        raise ValueError("MariaDB requires the separate boxtrack_inventory database")
    return create_engine(parsed, pool_pre_ping=True, hide_parameters=True)


@contextmanager
def inventory_session(engine: Engine, *, authorized_group_id: UUID, quantity_contract: int = 1):
    """Internal boundary: caller must already have verified authorization.

    This parameter is not a permission decision; never pass unverified request
    values here. MariaDB requires explicit predicates on every inventory query.
    PostgreSQL additionally enforces transaction-local row-level security.
    """
    if type(quantity_contract) is not int or quantity_contract not in (1, 2):
        raise ValueError("Unknown internal quantity contract")
    with _scoped_session(engine, authorized_group_id) as session:
        try:
            session.info["boxtrack_measured_mode"] = require_quantity_contract(
                session, authorized_group_id, quantity_contract)
            yield session
        finally:
            session.info.pop("boxtrack_measured_mode", None)


@contextmanager
def _scoped_session(engine, authorized_group_id):
    if (not isinstance(authorized_group_id, UUID)
            or authorized_group_id.version != 7
            or authorized_group_id.variant != RFC_4122):
        raise ValueError("A verified UUIDv7 household scope is required")
    with Session(engine, expire_on_commit=False) as session, session.begin():
        if engine.dialect.name == "postgresql":
            session.execute(
                text("SELECT set_config('boxtrack.group_id', :group_id, true)"),
                {"group_id": str(authorized_group_id)},
            )
        session.info["boxtrack_group_id"] = authorized_group_id
        try:
            yield session
        finally:
            session.info.pop("boxtrack_group_id", None)


@contextmanager
def _cost_candidate_session(engine: Engine, *, authorized_group_id: UUID):
    """Unmounted internal candidate, not a public API or generic opt-in.

    Caller must already have verified authorization. Require the explicit
    cost marker; permit only known quantity modes. No marker writer exists.
    The current inventory_session remains closed to marked households.
    Only unmounted candidate services and disposable integration tests may
    use this boundary until all mutation paths and history are integrated.
    """
    with _scoped_session(engine, authorized_group_id) as session:
        minimum, cost_mode = _locked_contract_modes(session, authorized_group_id)
        if cost_mode != 1 or minimum not in (None, 2):
            raise QuantityContractRequired("Inventory client upgrade required")
        session.info["boxtrack_measured_mode"] = minimum == 2
        session.info["boxtrack_cost_candidate"] = True
        try:
            yield session
        finally:
            session.info.pop("boxtrack_cost_candidate", None)
            session.info.pop("boxtrack_measured_mode", None)
