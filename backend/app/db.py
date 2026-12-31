from datetime import date, datetime
from uuid import uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    event,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from .config import settings


def uuid() -> str:
    return str(uuid4())


class Base(DeclarativeBase):
    pass


class Workspace(Base):
    __tablename__ = "workspaces"
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))


class User(Base):
    __tablename__ = "users"
    subject: Mapped[str] = mapped_column(String(255), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))


class Membership(Base):
    __tablename__ = "memberships"
    subject: Mapped[str] = mapped_column(ForeignKey("users.subject"), primary_key=True)
    tenant: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), primary_key=True)
    role: Mapped[str] = mapped_column(String(20))


class Equipment(Base):
    __tablename__ = "equipment"
    tenant: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), primary_key=True)
    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text)


class Maintenance(Base):
    __tablename__ = "maintenance"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid)
    tenant: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    equipment_code: Mapped[str] = mapped_column(String(32), index=True)
    serviced_on: Mapped[date] = mapped_column(Date)
    description: Mapped[str] = mapped_column(Text)


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("tenant", "title_key", "version"),
        UniqueConstraint("tenant", "sha256"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid)
    tenant: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    title: Mapped[str] = mapped_column(String(160))
    title_key: Mapped[str] = mapped_column(String(160))
    version: Mapped[str] = mapped_column(String(40))
    equipment_code: Mapped[str | None] = mapped_column(String(32), index=True)
    visibility: Mapped[str] = mapped_column(String(20))
    sha256: Mapped[str] = mapped_column(String(64))
    object_key: Mapped[str] = mapped_column(String(180))
    storage_bytes: Mapped[int | None] = mapped_column(BigInteger)
    job_touched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    index_id: Mapped[str] = mapped_column(String(36), default=uuid)
    current: Mapped[bool] = mapped_column(Boolean, default=True)
    requested_current: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    progress: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(String(250))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Page(Base):
    __tablename__ = "pages"
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True)
    number: Mapped[int] = mapped_column(Integer, primary_key=True)
    text: Mapped[str] = mapped_column(Text)


class Chunk(Base):
    __tablename__ = "chunks"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    page: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (Index("ix_conversations_membership_created", "tenant", "subject", "created_at", "id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid)
    tenant: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    subject: Mapped[str] = mapped_column(ForeignKey("users.subject"), index=True)
    title: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (Index("ix_messages_conversation_created", "conversation_id", "created_at", "id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid)
    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    citations: Mapped[list[dict]] = mapped_column(JSONB, default=list)
    status: Mapped[str | None] = mapped_column(String(20))
    answer_mode: Mapped[str | None] = mapped_column(String(16))
    generation_status: Mapped[str | None] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class Feedback(Base):
    __tablename__ = "feedback"
    __table_args__ = (UniqueConstraint("message_id", "subject"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid)
    tenant: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    subject: Mapped[str] = mapped_column(ForeignKey("users.subject"))
    message_id: Mapped[str] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"))
    rating: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str] = mapped_column(Text, default="")


class Audit(Base):
    __tablename__ = "audit"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid)
    tenant: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    subject: Mapped[str] = mapped_column(String(255))
    action: Mapped[str] = mapped_column(String(80))
    target: Mapped[str] = mapped_column(String(180))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


engine = create_engine(settings().database_url, pool_pre_ping=True, pool_size=8, max_overflow=4)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def _apply_scope(connection, scope: dict[str, str]) -> None:
    connection.exec_driver_sql("SET LOCAL ROLE fieldwork_request")
    connection.execute(
        text(
            "SELECT set_config('fieldwork.tenant', :tenant, true), "
            "set_config('fieldwork.subject', :subject, true), set_config('fieldwork.role', :role, true)"
        ),
        scope,
    )


@event.listens_for(SessionLocal, "after_begin")
def _restore_scope(db, transaction, connection) -> None:
    if not transaction.nested and (scope := db.info.get("request_scope")):
        _apply_scope(connection, scope)


def scope_request(db, *, tenant: str, subject: str, role: str) -> None:
    scope = {"tenant": tenant, "subject": subject, "role": role}
    if db.info.get("request_scope") == scope:
        return
    if db.info.get("request_scope"):
        raise ValueError("A database request cannot change identity")
    active = db.in_transaction()
    db.info["request_scope"] = scope
    if active:
        _apply_scope(db.connection(), scope)


def session():
    with SessionLocal() as db:
        yield db
