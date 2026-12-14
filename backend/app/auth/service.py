"""The rules for accounts and sessions (decisions 4, 9 and 10).

Called by routes.py with plain values, never with HTTP objects, so the worker and the tests can
use it too. Raises ApiError for expected problems. Never commits, except for one write that must
survive a failure (see failed_sign_in).
"""

import zoneinfo
from dataclasses import replace

from email_validator import EmailNotValidError, validate_email
from psycopg import Connection
from psycopg.rows import TupleRow

from app.auth import repository
from app.auth.models import CurrentUser, ReminderRecipient
from app.auth.passwords import (
    check_new_password,
    hash_password,
    needs_rehash,
    verify_dummy,
    verify_password,
)
from app.auth.rate_limits import check_login_limit, check_signup_limit
from app.auth.schemas import LoginRequest, RegisterRequest
from app.auth.tokens import new_token, token_hash
from app.config import get_settings
from app.db import one
from app.email.service import queue_email
from app.errors import ApiError

Conn = Connection[TupleRow]

PERSISTENT_LIFETIME = "30 days"  # "Keep me signed in"
BROWSER_LIFETIME = "12 hours"  # otherwise
VERIFY_LINK_LIFETIME = "48 hours"
VERIFY_LINKS_PER_HOUR = 3

# onboarding (purpose.md, section 2)


def complete_onboarding(conn: Conn, user: CurrentUser, mode: str) -> CurrentUser:
    """Save the survey answer. 409 if it was already given: the survey is shown only once."""
    onboarded_at = repository.mark_onboarded(conn, user.id, mode)
    if onboarded_at is None:
        raise ApiError(409, "already_onboarded", "You've already answered the welcome survey.")
    return replace(user, mode=mode, onboarded_at=onboarded_at)


# reminders (asked by the worker)


def reminder_recipient(conn: Conn, user_id: int) -> ReminderRecipient | None:
    return repository.find_reminder_recipient(conn, user_id)


# sessions


def start_session(
    conn: Conn, user_id: int, persistent: bool, user_agent: str | None, ip: str | None
) -> tuple[CurrentUser, str]:
    """Create a session. Returns the user and the raw token for the cookie (only its hash is
    stored)."""
    token = new_token()
    lifetime = PERSISTENT_LIFETIME if persistent else BROWSER_LIFETIME
    agent = user_agent[:500] if user_agent else None
    repository.insert_session(conn, user_id, token_hash(token), persistent, lifetime, agent, ip)
    return one(repository.find_session_user(conn, token_hash(token))), token


def authenticate(conn: Conn, token: str | None) -> CurrentUser:
    """The user of a valid session, or 401. Also slides the session's expiry."""
    user = repository.find_session_user(conn, token_hash(token)) if token else None
    if user is None:
        raise ApiError(401, "not_signed_in", "Sign in to continue.")
    repository.extend_session_if_stale(conn, user.session_id, PERSISTENT_LIFETIME, BROWSER_LIFETIME)
    return user


def end_session(conn: Conn, user: CurrentUser) -> None:
    repository.delete_session(conn, user.session_id)


# sign-up (decision 10)

CHECK_INBOX = "Check your inbox: we've sent you a link to confirm your email."


def normalize_email(raw: str) -> str:
    """A well-formed address, lowercased, or ApiError(422). No DNS lookups (they're slow)."""
    try:
        email = validate_email(raw.strip(), check_deliverability=False).normalized.lower()
    except EmailNotValidError as e:
        raise ApiError(422, "invalid_email", "Enter a valid email address.") from e
    if len(email) > 254:
        raise ApiError(422, "invalid_email", "Enter a valid email address.")
    return email


def check_time_zone(name: str) -> str:
    """A real IANA time zone name such as America/Toronto, or ApiError(422)."""
    try:
        zoneinfo.ZoneInfo(name)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError) as e:
        raise ApiError(422, "invalid_time_zone", "Unknown time zone.") from e
    return name


def register(conn: Conn, body: RegisterRequest, network: str) -> str:
    """Always the same outcome, whether or not the email has an account (decision 9)."""
    check_signup_limit(conn, network)
    email = normalize_email(body.email)
    check_new_password(body.password, email)
    time_zone = check_time_zone(body.time_zone)

    # Hashed on every path, so the response takes as long whether or not the account exists.
    password_hash = hash_password(body.password)
    account = repository.find_account(conn, email)

    if account is None:
        user_id = repository.create_account(conn, email, password_hash, time_zone)
        send_verify_email(conn, user_id, email)
    elif account.email_verified_at is None:
        # Whoever controls the inbox wins: the new sign-up replaces the old, unconfirmed one.
        repository.replace_unverified_password(conn, account.id, password_hash, time_zone)
        send_verify_email(conn, account.id, email)
    else:
        origin = get_settings().public_origin
        queue_email(
            conn,
            account.id,
            "signup_attempt",
            email,
            "Someone tried to create an App Tracker account with your email",
            {"sign_in_link": f"{origin}/sign-in", "reset_link": f"{origin}/forgot-password"},
        )

    repository.record_signup(conn, network)
    return CHECK_INBOX


def send_verify_email(conn: Conn, user_id: int, email: str) -> None:
    """Queue a fresh confirmation link, unless this inbox already got too many this hour."""
    if repository.verify_emails_last_hour(conn, user_id) >= VERIFY_LINKS_PER_HOUR:
        return
    token = new_token()
    repository.replace_verify_token(conn, user_id, token_hash(token), VERIFY_LINK_LIFETIME)
    queue_email(
        conn,
        user_id,
        "verify_email",
        email,
        "Confirm your email for App Tracker",
        {"link": f"{get_settings().public_origin}/verify-email?token={token}"},
    )


def resend_verify_email(conn: Conn, raw_email: str) -> str:
    """The same answer whether or not the email has an account."""
    account = repository.find_account(conn, raw_email.strip().lower())
    if account is not None and account.email_verified_at is None:
        send_verify_email(conn, account.id, account.email)
    return CHECK_INBOX


def verify_email(
    conn: Conn, token: str, keep_signed_in: bool, user_agent: str | None, ip: str
) -> tuple[CurrentUser, str]:
    """Use the link's token once, confirm the email, then sign the user in."""
    user_id = repository.use_verify_token(conn, token_hash(token))
    if user_id is None:
        raise ApiError(
            400, "invalid_link", "This link is invalid or has expired. Request a new one."
        )
    repository.mark_email_verified(conn, user_id)
    return start_session(conn, user_id, keep_signed_in, user_agent, ip)


# sign-in (data-model.md, section 4; decision 9)


def failed_sign_in(conn: Conn, email: str, network: str) -> ApiError:
    """Record a failed sign-in and return the error to raise.

    The one commit in a service: raising rolls back the request's transaction, which would
    otherwise undo this record, and the rate limit would never count anything.
    """
    repository.record_login_failure(conn, email, network)
    conn.commit()
    return ApiError(401, "invalid_credentials", "Email or password is incorrect.")


def login(
    conn: Conn, body: LoginRequest, user_agent: str | None, network: str
) -> tuple[CurrentUser, str]:
    # Only trimmed and lowercased: an address that isn't well-formed simply matches no account.
    email = body.email.strip().lower()
    check_login_limit(conn, email, network)  # before the password is even looked at

    account = repository.find_account(conn, email)
    if account is None:
        verify_dummy(body.password)  # spend the same time as a real check
        raise failed_sign_in(conn, email, network)
    if not verify_password(account.password_hash, body.password):
        raise failed_sign_in(conn, email, network)
    # Only reachable with the right password, so it reveals nothing to a stranger.
    if account.email_verified_at is None:
        raise ApiError(
            403, "email_not_confirmed", "Confirm your email first: check your inbox for the link."
        )

    repository.clear_login_failures(conn, email)
    if needs_rehash(account.password_hash):
        repository.replace_password_hash(conn, account.id, hash_password(body.password))
    return start_session(conn, account.id, body.keep_signed_in, user_agent, network)


# housekeeping (run hourly by the worker)


def delete_expired(conn: Conn) -> dict[str, int]:
    """Delete what auth no longer needs. Returns how many rows went, per table."""
    return {
        "sessions": repository.delete_expired_sessions(conn),
        "auth_tokens": repository.delete_old_tokens(conn),
        "rate_limit_events": repository.delete_old_rate_limit_events(conn),
    }
