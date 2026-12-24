"""The rules for the chat: who may ask, how much, and what is kept (decision 17)."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from psycopg import Connection
from psycopg.rows import TupleRow

from app.auth.models import CurrentUser
from app.chat import repository
from app.chat.assistant import Answer
from app.chat.models import Question, Source
from app.config import DEMO_EMAIL
from app.errors import ApiError

Conn = Connection[TupleRow]

LOST_AFTER = timedelta(minutes=3)  # still pending after this: e.g. the API restarted
KEPT_FOR = timedelta(days=30)
MAX_PENDING = 3  # per user, so one account can't fill the queue for everyone
REMEMBERED = 5  # earlier questions of the conversation given to Claude
SHOWN = 50

# Each question costs well under a cent. Counted when asked: a failed one may have cost too.
PER_DAY = 50  # per user
DEMO_PER_DAY = 20  # its password is public: anyone could spend the credit
PER_30_DAYS = 3_000  # by everyone together


def ask(
    conn: Conn, user: CurrentUser, conversation_id: UUID, text: str, *, available: bool
) -> tuple[Question, list[Question]]:
    """Record a question as pending, and return it with the ones it follows."""
    if not available:
        raise ApiError(503, "chat_unavailable", "Questions can't be answered right now.")
    repository.lock_questions(conn)
    pending, today, everyone = repository.count_questions(conn, user.id, LOST_AFTER)
    if pending >= MAX_PENDING:
        raise ApiError(
            429, "rate_limited", "Earlier questions are still being answered. Try again soon.",
            headers={"Retry-After": "5"},
        )  # fmt: skip
    if today >= (DEMO_PER_DAY if user.email == DEMO_EMAIL else PER_DAY):
        raise ApiError(
            429, "rate_limited", "You've reached today's limit of questions. Try again tomorrow.",
            headers={"Retry-After": "3600"},
        )  # fmt: skip
    if everyone >= PER_30_DAYS:
        raise ApiError(
            429, "rate_limited", "App Tracker has reached its limit of questions for now.",
            headers={"Retry-After": "86400"},
        )  # fmt: skip
    earlier = [
        q
        for q in repository.conversation(conn, user.id, conversation_id, REMEMBERED)
        if q.status == "ready"
    ]
    question = repository.add_question(conn, user.id, conversation_id, text)
    # Committed here, not at the end of the request: the thread that answers writes to this row
    # on another connection.
    conn.commit()
    return question, earlier


def conversation(
    conn: Conn, user: CurrentUser, conversation_id: UUID
) -> tuple[list[Question], dict[int, Source]]:
    """The questions of a conversation, and the applications their answers are about. Empty if it's
    someone else's, as if it didn't exist."""
    questions = repository.conversation(conn, user.id, conversation_id, SHOWN)
    ids = sorted({i for q in questions for i in q.application_ids})
    return [given_up(q) for q in questions], {
        s.id: s for s in repository.sources(conn, user.id, ids)
    }


def given_up(question: Question) -> Question:
    """A question that was lost is shown as failed, so the page stops waiting."""
    if question.status == "pending" and question.created_at < datetime.now(UTC) - LOST_AFTER:
        return Question(**{**question.__dict__, "status": "failed"})
    return question


def finish(conn: Conn, question_id: int, answer: Answer) -> None:
    repository.finish(
        conn, question_id, answer.text, answer.application_ids, answer.input_tokens,
        answer.output_tokens,
    )  # fmt: skip


def delete_expired(conn: Conn) -> dict[str, int]:
    return {"chat_questions": repository.delete_old(conn, KEPT_FOR)}
