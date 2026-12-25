from uuid import UUID

from fastapi import APIRouter, Depends

from app.assistant import service
from app.assistant.schemas import AskIn, AskOut, ConversationDetail, ConversationOut
from app.identity.deps import Context, require
from app.pagination import Page, PageParams, page_params

router = APIRouter(prefix="/assistant", tags=["assistant"])
use = require("assistant:use")


@router.post("/ask")
def ask(body: AskIn, context: Context = Depends(use)) -> AskOut:
    return service.ask(context, body.question, body.conversation_id)


@router.get("/conversations")
def list_conversations(
    context: Context = Depends(use), params: PageParams = Depends(page_params)
) -> Page[ConversationOut]:
    return service.conversations(context, params)


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: UUID, context: Context = Depends(use)) -> ConversationDetail:
    return service.detail(context, conversation_id)


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: UUID, context: Context = Depends(use)) -> None:
    service.remove(context, conversation_id)
