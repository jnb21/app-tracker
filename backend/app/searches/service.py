"""The rules for searches (data-model.md, section 5).

A search that isn't the user's is answered with 404, never 403, so ids reveal nothing (hld.md).
"""

from psycopg import Connection, errors
from psycopg.rows import TupleRow

from app.errors import ApiError
from app.searches import repository
from app.searches.models import Search
from app.searches.schemas import CreateSearchRequest, UpdateSearchRequest

Conn = Connection[TupleRow]

NOT_FOUND = ApiError(404, "not_found", "This search doesn't exist.")


def list_searches(conn: Conn, user_id: int, include_archived: bool) -> list[Search]:
    return repository.list_searches(conn, user_id, include_archived)


def get_search(conn: Conn, user_id: int, search_id: int) -> Search:
    """The user's search, or 404. Other features call this to check ownership."""
    search = repository.find_search(conn, user_id, search_id)
    if search is None:
        raise NOT_FOUND
    return search


def create_search(conn: Conn, user_id: int, body: CreateSearchRequest) -> Search:
    term = f"{body.term_season.title()} {body.term_year}"
    try:
        return repository.create_internship_search(
            conn, user_id, body.name or term, body.term_season, body.term_year
        )
    except errors.UniqueViolation as e:
        raise ApiError(409, "search_exists", f"You already have a search for {term}.") from e


def update_search(conn: Conn, user_id: int, search_id: int, body: UpdateSearchRequest) -> Search:
    search = repository.update_search(conn, user_id, search_id, body.name, body.archived)
    if search is None:
        raise NOT_FOUND
    return search


def delete_search(conn: Conn, user_id: int, search_id: int) -> None:
    try:
        deleted = repository.delete_search(conn, user_id, search_id)
    except errors.ForeignKeyViolation as e:
        raise ApiError(
            409, "search_not_empty", "This search has applications. Archive it instead."
        ) from e
    if not deleted:
        raise NOT_FOUND
