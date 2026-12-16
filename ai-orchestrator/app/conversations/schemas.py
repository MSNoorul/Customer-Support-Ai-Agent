from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


class ApiModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


ConversationStatus = Literal["ACTIVE", "ESCALATED", "HUMAN", "CLOSED"]


class Conversation(ApiModel):
    id: UUID
    status: ConversationStatus
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None = None


class Message(ApiModel):
    id: UUID
    seq: int
    role: Literal["USER", "ASSISTANT", "HUMAN_AGENT", "SYSTEM"]
    content: str
    citations: list[Any] = []
    created_at: datetime


class ConversationDetail(Conversation):
    messages: list[Message]


class ConversationPage(ApiModel):
    items: list[Conversation]
    next_cursor: str | None = None


class SendMessage(ApiModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")

    content: str = Field(min_length=1, max_length=2000)
    client_message_id: str = Field(min_length=8, max_length=128)
