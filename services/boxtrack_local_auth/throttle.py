"""Bound expensive password attempts before KDF, across processes/restarts.

One local owner, one fixed-window budget. No untrusted IP/username buckets,
unbounded rows or process-local rate counters. Not a distributed edge
DoS defence; an attacker with network access can exhaust the shared budget.
"""
from time import time

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from services.boxtrack_application.inventory_reads import InventoryAccessUnavailable
from .database import require_local_auth_engine
from .models import LoginBudget

WINDOW_SECONDS = 60
MAX_ATTEMPTS = 5


class LoginRateLimited(RuntimeError):
    def __init__(self, retry_after: int):
        super().__init__("Too many sign-in attempts")
        self.retry_after = retry_after


class LoginThrottle:
    def __init__(self, engine, *, environ=None):
        require_local_auth_engine(engine, environ=environ)
        self._engine = engine

    def reserve(self) -> None:
        """Commit one attempt before starting password verification."""
        try:
            with Session(self._engine) as session, session.begin():
                row = session.scalar(select(LoginBudget).where(
                    LoginBudget.singleton == 1).with_for_update())
                if row is None:
                    raise InventoryAccessUnavailable("Local login budget unavailable")
                now = int(time())
                if now < row.window_started_at:
                    raise InventoryAccessUnavailable("Local login clock unavailable")
                if now >= row.window_started_at + WINDOW_SECONDS:
                    row.window_started_at = now
                    row.attempts = 0
                if row.attempts >= MAX_ATTEMPTS:
                    raise LoginRateLimited(row.window_started_at + WINDOW_SECONDS - now)
                row.attempts += 1
                session.flush()
        except SQLAlchemyError:
            raise InventoryAccessUnavailable("Local login budget unavailable") from None
