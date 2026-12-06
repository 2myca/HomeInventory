"""First local owner; no GroundCore identities or credentials in this schema."""
from uuid import UUID

from sqlalchemy import (BigInteger, Boolean, CheckConstraint, ForeignKey, Index,
                        Integer, MetaData, String, Text, Uuid, text)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from .database import SCHEMA


class LocalBase(DeclarativeBase):
    metadata = MetaData(schema=SCHEMA)


class LocalOwner(LocalBase):
    __tablename__ = "local_owner"
    singleton: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    account_id: Mapped[UUID] = mapped_column(Uuid(native_uuid=False), unique=True)
    group_id: Mapped[UUID] = mapped_column(Uuid(native_uuid=False))
    username: Mapped[str] = mapped_column(String(64))
    password_hash: Mapped[str] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean)
    auth_epoch: Mapped[int] = mapped_column(BigInteger, server_default=text("1"), nullable=False)
    __table_args__ = (CheckConstraint("singleton = 1", name="ck_local_owner_singleton"),
                      CheckConstraint("auth_epoch > 0", name="ck_local_owner_auth_epoch"))


class LocalSession(LocalBase):
    """Opaque credential hash, never the browser's raw token."""
    __tablename__ = "local_sessions"
    id: Mapped[UUID] = mapped_column(Uuid(native_uuid=False), primary_key=True)
    account_id: Mapped[UUID] = mapped_column(Uuid(native_uuid=False),
        ForeignKey(f"{SCHEMA}.local_owner.account_id", ondelete="CASCADE"))
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    auth_epoch: Mapped[int] = mapped_column(BigInteger)
    issued_at: Mapped[int] = mapped_column(BigInteger)
    last_seen_at: Mapped[int] = mapped_column(BigInteger)
    idle_expires_at: Mapped[int] = mapped_column(BigInteger)
    absolute_expires_at: Mapped[int] = mapped_column(BigInteger)
    __table_args__ = (
        CheckConstraint("auth_epoch > 0", name="ck_local_session_auth_epoch"),
        CheckConstraint("issued_at <= last_seen_at AND last_seen_at < idle_expires_at "
                        "AND idle_expires_at <= absolute_expires_at", name="ck_local_session_times"),
        Index("local_sessions_owner_idx", "account_id"),
    )


class LoginBudget(LocalBase):
    """Single installation-wide pre-KDF budget, independent of owner existence."""
    __tablename__ = "login_budget"
    singleton: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    window_started_at: Mapped[int] = mapped_column(BigInteger)
    attempts: Mapped[int] = mapped_column(Integer)
    __table_args__ = (CheckConstraint("singleton = 1", name="ck_login_budget_singleton"),
                      CheckConstraint("attempts >= 0", name="ck_login_budget_attempts"))
