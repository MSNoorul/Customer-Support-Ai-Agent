"""Customer chat API (docs/api-contracts.md §2.1, §2.2): FR-01..FR-04."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from fastapi.responses import StreamingResponse

from app.auth.dependency import Principal, require_customer
from app.conversations.schemas import (
    Conversation,
    ConversationDetail,
    ConversationPage,
    SendMessage,
)

router = APIRouter(prefix="/v1/conversations", tags=["conversations"])

Customer = Annotated[Principal, Depends(require_customer)]


@router.post("", response_model=Conversation, status_code=status.HTTP_201_CREATED)
async def create_conversation(
    request: Request,
    response: Response,
    principal: Customer,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=128)],
) -> Conversation:
    conv, created = await request.app.state.repo.create(principal.sub, idempotency_key)
    if not created:
        response.status_code = status.HTTP_200_OK
    return conv


@router.get("", response_model=ConversationPage)
async def list_conversations(
    request: Request,
    principal: Customer,
    status_filter: Annotated[
        Literal["ACTIVE", "ESCALATED", "HUMAN", "CLOSED"] | None, Query(alias="status")
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query(max_length=512)] = None,
) -> ConversationPage:
    return await request.app.state.repo.list_owned(principal.sub, status_filter, limit, cursor)


@router.get("/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(
    request: Request, principal: Customer, conversation_id: UUID
) -> ConversationDetail:
    return await request.app.state.repo.get(principal.sub, conversation_id)


@router.post("/{conversation_id}/close", response_model=Conversation)
async def close_conversation(
    request: Request, principal: Customer, conversation_id: UUID
) -> Conversation:
    return await request.app.state.repo.close(principal.sub, conversation_id)


@router.post("/{conversation_id}/messages")
async def send_message(
    request: Request, principal: Customer, conversation_id: UUID, body: SendMessage
) -> StreamingResponse:
    events = await request.app.state.runs.send(
        principal, conversation_id, body.content, body.client_message_id
    )
    return StreamingResponse(
        events,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
