from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import StringConstraints

from app.identity.schemas import Schema

Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class AskIn(Schema):
    question: Question
    conversation_id: UUID | None = None


class LinkOut(Schema):
    type: Literal["shipment", "invoice", "document", "carrier", "exception", "article"]
    id: str
    label: str


class StatementOut(Schema):
    kind: Literal["fact", "calculated", "prediction", "recommendation", "missing"]
    text: str
    links: list[LinkOut]


class AnswerSectionOut(Schema):
    tool: str
    title: str
    agent: str
    source: str
    as_of: datetime
    statements: list[StatementOut]


class AnswerOut(Schema):
    sections: list[AnswerSectionOut]
    limitations: list[str]
    suggestions: list[str]


class ToolRunOut(Schema):
    agent: str
    tool: str
    args: dict[str, Any]
    status: Literal["ok", "denied", "failed"]
    duration_ms: int
    error: str | None


class MessageOut(Schema):
    id: UUID
    role: Literal["user", "assistant"]
    text: str
    answer: AnswerOut | None
    trace: list[ToolRunOut]
    created_at: datetime


class AskOut(Schema):
    conversation_id: UUID
    message: MessageOut


class ConversationOut(Schema):
    id: UUID
    title: str
    updated_at: datetime


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]
