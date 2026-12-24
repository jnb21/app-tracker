"""Helper: answers questions in background threads, so no request or database connection waits for
Claude."""

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import cast
from zoneinfo import ZoneInfo

from fastapi import Request

from app.auth.models import CurrentUser
from app.chat import service
from app.chat.assistant import Answer, Assistant
from app.chat.lookups import Lookups
from app.chat.models import Question
from app.db import Pool
from app.embeddings import Embedder

logger = logging.getLogger(__name__)

THREADS = 4


class ChatRunner:
    def __init__(self, pool: Pool, assistant: Assistant | None, embedder: Embedder | None) -> None:
        self.pool = pool
        self.assistant = assistant  # null without an API key: questions are refused
        self.embedder = embedder
        self.executor = ThreadPoolExecutor(THREADS, thread_name_prefix="chat")

    def submit(self, user: CurrentUser, question: Question, earlier: list[Question]) -> None:
        self.executor.submit(self.run, user, question, earlier)

    def run(self, user: CurrentUser, question: Question, earlier: list[Question]) -> None:
        """Never raises: nobody waits for this thread, so an error would vanish."""
        try:
            answer = Answer()
            try:
                if self.assistant:
                    today = datetime.now(ZoneInfo(user.time_zone)).date()
                    lookups = Lookups(self.pool, user, self.embedder, today)
                    answer = self.assistant.answer(question.question, earlier, today, lookups)
            except Exception:
                logger.exception("Question %s stopped on an error", question.id)
            with self.pool.connection() as conn:
                service.finish(conn, question.id, answer)
        except Exception:
            logger.exception("The answer to question %s couldn't be stored", question.id)

    def stop(self) -> None:
        self.executor.shutdown(wait=True, cancel_futures=True)


def get_chat(request: Request) -> ChatRunner:
    return cast(ChatRunner, request.app.state.chat)
