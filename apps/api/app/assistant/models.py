"""Conversations with the assistant and what each answer was made from."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import ForeignKey, Index, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models_common import TZ, TenantRow, same_org


class Conversation(TenantRow, Base):
    __tablename__ = "ai_conversations"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    __table_args__ = (
        UniqueConstraint("id", "organization_id"),
        Index("ix_ai_conversations_owner", "organization_id", "user_id", "updated_at"),
    )


class Message(TenantRow, Base):
    __tablename__ = "ai_messages"
    conversation_id: Mapped[UUID]
    role: Mapped[str] = mapped_column(String(10))  # user | assistant
    text: Mapped[str] = mapped_column(String(1000), default="")
    answer: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # The projects the asker could see then. None: all of them.
    projects: Mapped[list[str] | None] = mapped_column(JSONB(none_as_null=True))
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.clock_timestamp())
    __table_args__ = (
        UniqueConstraint("id", "organization_id"),
        same_org("conversation_id", "ai_conversations"),
        Index("ix_ai_messages_conversation", "conversation_id", "created_at"),
    )


class ToolRun(TenantRow, Base):
    __tablename__ = "ai_tool_runs"
    message_id: Mapped[UUID] = mapped_column(index=True)
    position: Mapped[int]
    agent: Mapped[str] = mapped_column(String(40))
    tool: Mapped[str] = mapped_column(String(40))
    args: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(10))  # ok | denied | failed
    duration_ms: Mapped[int]
    error: Mapped[str | None] = mapped_column(String(300))
    __table_args__ = (same_org("message_id", "ai_messages"),)
