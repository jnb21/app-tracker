"""Email for other features to use: queue it now, the worker sends it (decision 5)."""

import re
from pathlib import Path
from string import Template

from psycopg import Connection
from psycopg.rows import TupleRow

from app.email import repository

TEMPLATES_DIR = Path(__file__).parent / "templates"

# Template names come from the outbox's CHECK list. Checked again here so a name can never
# reach outside TEMPLATES_DIR.
TEMPLATE_NAME = re.compile(r"[a-z_]+")


def queue_email(
    conn: Connection[TupleRow],
    user_id: int,
    template: str,
    to_address: str,
    subject: str,
    params: dict[str, str],
) -> None:
    """Add an email to the outbox, in the caller's transaction: it is sent only if that commits."""
    repository.insert_email(conn, user_id, template, to_address, subject, params)


def render_body(template: str, params: dict[str, str]) -> str:
    """The plain-text body of an outbox email: templates/<template>.txt with its $params filled in.

    Raises ValueError for an unknown template or a missing param, so a half-filled email is
    never sent.
    """
    path = TEMPLATES_DIR / f"{template}.txt"
    if not TEMPLATE_NAME.fullmatch(template) or not path.is_file():
        raise ValueError(f"no email template named {template!r}")
    try:
        return Template(path.read_text()).substitute(params)
    except KeyError as e:
        raise ValueError(f"email template {template!r} needs the param {e.args[0]!r}") from e
