"""Tables of the assistant (as_). Conversations belong to one person in one organisation; nobody else can open them."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, ForeignKey, Integer, String, Text, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, UTCDateTime
from app.delivery.models import _uuid, utcnow


class AsConversation(Base):
    __tablename__ = "as_conversations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    user: Mapped[str] = mapped_column(String(120), index=True)
    title: Mapped[str] = mapped_column(String(200), default="New conversation")
    project_id: Mapped[str | None] = mapped_column(String(36), nullable=True)      # the scope the conversation resolved last
    scope: Mapped[dict] = mapped_column(JSON, default=dict)                           # project, period: kept for follow-ups
    deleted: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    last_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, index=True)


class AsMessage(Base):
    __tablename__ = "as_messages"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("as_conversations.id", ondelete="CASCADE"), index=True)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    role: Mapped[str] = mapped_column(String(12))                  # user | assistant
    text: Mapped[str] = mapped_column(Text, default="")
    intent: Mapped[str | None] = mapped_column(String(80), nullable=True)
    outcome: Mapped[str] = mapped_column(String(20), default="answered")   # answered | denied | refused | clarify | unknown | failed
    page: Mapped[dict] = mapped_column(JSON, default=dict)         # where the person was: a hint, never a right
    scope: Mapped[dict] = mapped_column(JSON, default=dict)        # the project and period the answer is about
    data: Mapped[dict] = mapped_column(JSON, default=dict)         # rows, metrics, sources, as_of, definition, limitations
    card: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # an action prepared for confirmation
    model: Mapped[str | None] = mapped_column(String(80), nullable=True)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    correlation_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)   # the request (app/correlation.py)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0, server_default="0")       # of the local model, when one was asked
    tokens_out: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, index=True)


class AsToolCall(Base):
    __tablename__ = "as_tool_calls"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    message_id: Mapped[str] = mapped_column(ForeignKey("as_messages.id", ondelete="CASCADE"), index=True)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    capability: Mapped[str] = mapped_column(String(80), index=True)
    outcome: Mapped[str] = mapped_column(String(20))               # ok | denied | off | failed | proposed | executed
    reason: Mapped[str] = mapped_column(Text, default="")
    inputs: Mapped[dict] = mapped_column(JSON, default=dict)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, index=True)
    correlation_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)


class AsFeedback(Base):
    __tablename__ = "as_feedback"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    message_id: Mapped[str] = mapped_column(ForeignKey("as_messages.id", ondelete="CASCADE"), index=True)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    user: Mapped[str] = mapped_column(String(120))
    rating: Mapped[str] = mapped_column(String(30))
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class AsUserAccess(Base):
    """The level "user" of the settings: an administrator can switch the assistant off for a person, or make it read-only for them."""
    __tablename__ = "as_user_access"
    __table_args__ = (UniqueConstraint("tenant_id", "user"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    user: Mapped[str] = mapped_column(String(120))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    read_only: Mapped[bool] = mapped_column(Boolean, default=False)
    note: Mapped[str] = mapped_column(Text, default="")
    set_by: Mapped[str] = mapped_column(String(120))
    set_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
