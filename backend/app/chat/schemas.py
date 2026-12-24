"""Request and response bodies: the API contract for the chat (decision 11)."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, StringConstraints

from app.chat.models import Question, Source


class AskRequest(BaseModel):
    # Made by the page: questions with the same one follow each other.
    conversation_id: UUID
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
    ]


class SourceResponse(BaseModel):
    application_id: int
    search_id: int
    company: str
    role: str


class QuestionResponse(BaseModel):
    id: int
    question: str
    status: Literal["pending", "ready", "failed"]
    answer: str | None  # plain text
    sources: list[SourceResponse]

    @classmethod
    def of(cls, question: Question, sources: dict[int, Source]) -> Self:
        return cls.model_validate(
            {
                "id": question.id,
                "question": question.question,
                "status": question.status,
                "answer": question.answer,
                "sources": [
                    SourceResponse(
                        application_id=s.id, search_id=s.search_id, company=s.company, role=s.role
                    )
                    for i in question.application_ids
                    if (s := sources.get(i))  # deleted since
                ],
            }
        )
