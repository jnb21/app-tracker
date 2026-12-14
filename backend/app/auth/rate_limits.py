"""Helper: the rate-limit rules (data-model.md, section 4). The counting SQL is in repository.py."""

from psycopg import Connection
from psycopg.rows import TupleRow

from app.auth import repository
from app.config import DEMO_EMAIL
from app.errors import ApiError

SIGNUPS_PER_HOUR = 20
FAILURES_PER_NETWORK = 3  # per email, from one network, in 15 minutes
FAILURES_PER_EMAIL = 10  # per email, from anywhere, in 1 hour


def rate_limited(message: str, wait: int | None) -> ApiError:
    return ApiError(429, "rate_limited", message, headers={"Retry-After": str(max(wait or 1, 1))})


def check_signup_limit(conn: Connection[TupleRow], network: str) -> None:
    count, wait = repository.recent_signups(conn, network)
    if count >= SIGNUPS_PER_HOUR:
        raise rate_limited("Too many sign-ups from your network. Try again later.", wait)


def check_login_limit(conn: Connection[TupleRow], email: str, network: str) -> None:
    """Checked before the password is even looked at. The demo account has no limit per email
    from anywhere: its password is public, and anyone could otherwise lock it for everyone."""
    here, here_wait, anywhere, anywhere_wait = repository.recent_login_failures(
        conn, email, network
    )
    if email == DEMO_EMAIL:
        anywhere = 0
    waits = [
        wait or 1
        for reached, wait in (
            (here >= FAILURES_PER_NETWORK, here_wait),
            (anywhere >= FAILURES_PER_EMAIL, anywhere_wait),
        )
        if reached
    ]
    if waits:
        raise rate_limited(
            "Too many failed sign-ins. Try again later or reset your password.", max(waits)
        )
