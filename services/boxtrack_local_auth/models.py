"""First local owner; no GroundCore identities or credentials in this schema."""
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, Integer, MetaData, String, Text, Uuid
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
    __table_args__ = (CheckConstraint("singleton = 1", name="ck_local_owner_singleton"),)
