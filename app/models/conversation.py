from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Index, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Identified


class Record(Identified):
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Conversation(Record, Base):
    __tablename__ = "conversations"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    thread_id: Mapped[UUID] = mapped_column(default=uuid4, unique=True)


class Turn(Record):
    conversation_id: Mapped[UUID] = mapped_column(ForeignKey("conversations.id"), index=True)


class Message(Turn, Base):
    __tablename__ = "conversation_messages"
    role: Mapped[str]
    content: Mapped[str]
    cards: Mapped[list] = mapped_column(JSONB)


class AgentRun(Turn, Base):
    __tablename__ = "agent_runs"
    __table_args__ = (UniqueConstraint("conversation_id", "request_id"),)
    request_id: Mapped[UUID]
    status: Mapped[str]
    metrics: Mapped[dict] = mapped_column(JSONB)
    response: Mapped[dict | None] = mapped_column(JSONB)
    request_hash: Mapped[str]


class AgentApproval(Turn, Base):
    __tablename__ = "agent_approvals"
    __table_args__ = (
        Index(
            "one_pending_approval",
            "conversation_id",
            unique=True,
            postgresql_where=text("status = 'PENDING'"),
        ),
    )
    status: Mapped[str]
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    action: Mapped[dict] = mapped_column(JSONB)
    summary: Mapped[dict] = mapped_column(JSONB)
    decision_run: Mapped[UUID | None] = mapped_column(ForeignKey("agent_runs.id"), unique=True)


class AgentToolCall(Record, Base):
    __tablename__ = "agent_tool_calls"
    run_id: Mapped[UUID] = mapped_column(ForeignKey("agent_runs.id"), index=True)
    name: Mapped[str]
    status: Mapped[str]
    latency_ms: Mapped[int | None]


class LLMAdmission(Base):
    __tablename__ = "llm_admissions"
    run_id: Mapped[UUID] = mapped_column(ForeignKey("agent_runs.id"), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
