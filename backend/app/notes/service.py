"""The rules for notes (data-model.md, section 8). A note that isn't the user's is 404."""

from psycopg import Connection
from psycopg.rows import TupleRow

from app.applications import service as applications_service
from app.auth.models import CurrentUser
from app.errors import ApiError
from app.notes import repository
from app.notes.models import Note

Conn = Connection[TupleRow]

NOT_FOUND = ApiError(404, "not_found", "This note doesn't exist.")


def list_notes(conn: Conn, user: CurrentUser, application_id: int) -> list[Note]:
    applications_service.get_application(conn, user, application_id)  # 404 if not the user's
    return repository.list_notes(conn, application_id)


def add_note(conn: Conn, user: CurrentUser, application_id: int, body: str) -> Note:
    applications_service.get_application(conn, user, application_id)
    return repository.insert_note(conn, application_id, body)


def edit_note(conn: Conn, user: CurrentUser, note_id: int, body: str) -> Note:
    note = repository.update_note(conn, user.id, note_id, body)
    if note is None:
        raise NOT_FOUND
    return note


def delete_note(conn: Conn, user: CurrentUser, note_id: int) -> None:
    """Permanent: the app asks for confirmation first."""
    if not repository.delete_note(conn, user.id, note_id):
        raise NOT_FOUND
