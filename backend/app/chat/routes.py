"""The HTTP routes for the chat (decision 11)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from psycopg import Connection
from psycopg.rows import TupleRow

from app.auth.dependencies import current_user
from app.auth.models import CurrentUser
from app.chat import service
from app.chat.runner import ChatRunner, get_chat
from app.chat.schemas import AskRequest, QuestionResponse
from app.db import get_db

router = APIRouter(prefix="/api/chat")

Db = Annotated[Connection[TupleRow], Depends(get_db)]
User = Annotated[CurrentUser, Depends(current_user)]


@router.post("/questions", status_code=202)
def ask(
    body: AskRequest, user: User, db: Db, chat: Annotated[ChatRunner, Depends(get_chat)]
) -> QuestionResponse:
    """Ask about one's own applications. The answer comes later, in the conversation."""
    question, earlier = service.ask(
        db, user, body.conversation_id, body.question, available=chat.assistant is not None
    )
    chat.submit(user, question, earlier)
    return QuestionResponse.of(question, {})


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: UUID, user: User, db: Db) -> list[QuestionResponse]:
    """Its questions, oldest first. Call again while the last one is pending."""
    questions, sources = service.conversation(db, user, conversation_id)
    return [QuestionResponse.of(q, sources) for q in questions]
