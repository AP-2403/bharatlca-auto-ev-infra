"""Transactional ORM sessions using the existing writer pool and database URL."""
from datetime import datetime
from typing import ClassVar

from sqlalchemy import BigInteger, DateTime, Text, create_engine, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from sqlalchemy.pool import NullPool

from db.connect import orm_connection

engine = create_engine("postgresql+psycopg://", creator=orm_connection, poolclass=NullPool, hide_parameters=True)
Session = sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    type_annotation_map: ClassVar[dict] = {datetime: DateTime(timezone=True), str: Text, int: BigInteger}


class User(Base):
    __tablename__ = "app_user"
    __table_args__: ClassVar[dict] = {"schema": "auth"}
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str]
    name: Mapped[str]
    role: Mapped[str]
    password_hash: Mapped[str | None]
    google_sub: Mapped[str | None]
    disabled: Mapped[bool] = mapped_column(server_default="false")
    prefs: Mapped[dict] = mapped_column(JSONB, server_default="{}")
    password_changed_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    last_login_at: Mapped[datetime | None]


class LoginSession(Base):
    __tablename__ = "app_session"
    __table_args__: ClassVar[dict] = {"schema": "auth"}
    token_hash: Mapped[bytes] = mapped_column(primary_key=True)
    user_id: Mapped[int | None]
    role: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    expires_at: Mapped[datetime]
    last_seen_at: Mapped[datetime | None]
    user_agent: Mapped[str | None]
    ip: Mapped[str | None]


class ApiToken(Base):
    __tablename__ = "api_token"
    __table_args__: ClassVar[dict] = {"schema": "auth"}
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int]
    name: Mapped[str]
    prefix: Mapped[str]
    token_hash: Mapped[bytes]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    expires_at: Mapped[datetime]
    last_used_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]


class Event(Base):
    __tablename__ = "event"
    __table_args__: ClassVar[dict] = {"schema": "auth"}
    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int | None]
    actor_label: Mapped[str | None]
    action: Mapped[str]
    target: Mapped[str | None]
    detail: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    ip: Mapped[str | None]
    at: Mapped[datetime] = mapped_column(server_default=func.now())


class SavedQuery(Base):
    __tablename__ = "saved_query"
    __table_args__: ClassVar[dict] = {"schema": "auth"}
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int]
    name: Mapped[str]
    sql: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Submission(Base):
    __tablename__ = "submission"
    id: Mapped[int] = mapped_column(primary_key=True)
    submitter: Mapped[str]
    template_kind: Mapped[str]
    payload: Mapped[dict] = mapped_column(JSONB)
    check_results: Mapped[dict | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(server_default="submitted")
    reviewer: Mapped[str | None]
    release_version: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    actor: Mapped[str]
    action: Mapped[str]
    object_type: Mapped[str]
    object_id: Mapped[str]
    before: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    after: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    at: Mapped[datetime] = mapped_column(server_default=func.now())


class Release(Base):
    __tablename__ = "release"
    version: Mapped[str] = mapped_column(primary_key=True)
    git_sha: Mapped[str]
    data_hash: Mapped[str]
    doi: Mapped[str | None]
    notes: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
