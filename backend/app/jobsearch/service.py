"""Searching job descriptions by meaning and by exact words (decision 15).

Indexing has two steps, so exact words work even when Cloudflare doesn't: split the text and store
it, then add the vectors."""

import hashlib
import logging
from dataclasses import dataclass

from psycopg import Connection
from psycopg.rows import TupleRow

from app.auth.models import CurrentUser
from app.embeddings import Embedder, EmbeddingError
from app.jobsearch import repository
from app.jobsearch.chunks import split
from app.jobsearch.models import Passage

logger = logging.getLogger(__name__)

Conn = Connection[TupleRow]

EMBED_AT_ONCE = 20
CANDIDATES = 20  # from each of the two searches, before they're merged
RESULTS = 12
PER_APPLICATION = 2  # one long posting mustn't fill the results
QUESTION_TIMEOUT = 4  # seconds: past that, exact words alone are better than waiting


# indexing (the worker)


def index_changed(conn: Conn) -> bool:
    """Split the description of one application that changed. False when there's none left."""
    source = repository.next_changed(conn)
    if source is None:
        return False
    # Moving an application to another stage changes it too, but not its text.
    text = source.job_description or ""
    digest = hashlib.sha256(text.encode()).digest()
    with conn.transaction():
        saved = repository.save_index(conn, source.application_id, digest, source.updated_at)
        if saved and digest != source.source_hash:
            repository.replace_chunks(conn, source.application_id, source.user_id, split(text))
    return True


def embed_waiting(conn: Conn, embedder: Embedder) -> bool:
    """Add the vectors of the next passages. False when there's none left. EmbeddingError if
    Cloudflare can't be used: they wait."""
    waiting = repository.without_embedding(conn, EMBED_AT_ONCE)
    if not waiting:
        return False
    vectors = embedder.embed([p.content for p in waiting])
    with conn.transaction():
        repository.set_embeddings(
            conn, [(p.chunk_id, v) for p, v in zip(waiting, vectors, strict=True)]
        )
    return True


# searching


@dataclass(frozen=True)
class Found:
    passages: list[Passage]  # best first
    by_meaning: bool


def search(
    conn: Conn, user: CurrentUser, text: str, search_id: int | None, embedder: Embedder | None
) -> Found:
    """The passages that best answer `text`, among this user's applications only."""
    vector = vector_of(text, embedder)
    return Found(best(conn, user.id, search_id, text, vector), by_meaning=vector is not None)


def vector_of(text: str, embedder: Embedder | None) -> list[float] | None:
    """Null when meaning isn't available: `best` then uses exact words only."""
    if embedder is None:
        return None
    try:
        [vector] = embedder.embed([text], timeout=QUESTION_TIMEOUT)
    except EmbeddingError as e:
        logger.warning("Searching by exact words only: %s", e)
        return None
    return vector


def best(
    conn: Conn, user_id: int, search_id: int | None, text: str, vector: list[float] | None
) -> list[Passage]:
    """Meaning understands questions, and exact words find names such as ISO14443. In a question,
    words like "work" are everywhere, so beside the meaning only passages with every word count.
    Measured in evals/."""
    by_words = repository.with_words(
        conn, user_id, search_id, text, CANDIDATES, every=vector is not None
    )
    if vector is None:
        return merge([by_words])
    return merge([by_words, repository.nearest(conn, user_id, search_id, vector, CANDIDATES)])


def merge(rankings: list[list[Passage]]) -> list[Passage]:
    """One list out of several (reciprocal rank fusion). Their scores can't be compared, but their
    order can: a passage near the top of both lists comes first."""
    scores: dict[int, float] = {}
    passages: dict[int, Passage] = {}
    for ranking in rankings:
        for rank, passage in enumerate(ranking, 1):
            passages[passage.chunk_id] = passage
            scores[passage.chunk_id] = scores.get(passage.chunk_id, 0) + 1 / (60 + rank)

    kept: list[Passage] = []
    per_application: dict[int, int] = {}
    for chunk_id in sorted(scores, key=lambda c: (-scores[c], c)):
        application_id = passages[chunk_id].application_id
        if per_application.get(application_id, 0) < PER_APPLICATION:
            per_application[application_id] = per_application.get(application_id, 0) + 1
            kept.append(passages[chunk_id])
    return kept[:RESULTS]
