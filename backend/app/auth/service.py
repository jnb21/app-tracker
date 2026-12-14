"""The rules for accounts and sessions (decisions 4, 9 and 10).

Called by routes.py with plain values, never with HTTP objects, so the worker and the tests can
use it too. Raises ApiError for expected problems. Never commits, except for one write that must
survive a failure (see failed_sign_in).
"""

import zoneinfo
from dataclasses import replace
from datetime import datetime, timedelta

from email_validator import EmailNotValidError, validate_email
from psycopg import Connection, errors
from psycopg.rows import TupleRow

from app.auth import repository
from app.auth.models import CurrentUser, ReminderRecipient, SessionInfo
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
from app.config import DEMO_EMAIL, DEMO_PASSWORD, get_settings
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


# the shared demo account (app/demo/ fills it with sample data)

DEMO_NAME = "Demo User"
DEMO_LOCKED = ApiError(
    403,
    "demo_account",
    "This is the shared demo account, so this can't be changed. Create your own account to try it.",
)


def is_demo(user: CurrentUser) -> bool:
    return user.email == DEMO_EMAIL


def refuse_on_demo(user: CurrentUser) -> None:
    """Everyone shares this account: nobody may lock the others out or change it for them."""
    if is_demo(user):
        raise DEMO_LOCKED


def save_demo_user(conn: Conn) -> int:
    """Create the demo account or repair it, and return its id. The password is hashed again only
    if it no longer matches (hashing is slow on purpose)."""
    account = repository.find_account(conn, DEMO_EMAIL)
    if account is not None and verify_password(account.password_hash, DEMO_PASSWORD):
        password_hash = account.password_hash
    else:
        password_hash = hash_password(DEMO_PASSWORD)
    return repository.save_demo_user(conn, DEMO_EMAIL, DEMO_NAME, password_hash)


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


# password reset (lld.md, section 2)

RESET_LINK_LIFETIME = "1 hour"
RESET_LINKS_PER_HOUR = 3
RESET_REQUESTED = "If an account uses this email, we've sent it a link to reset the password."


def request_password_reset(conn: Conn, raw_email: str) -> str:
    """The same answer whether or not the email has an account (decision 9)."""
    account = repository.find_account(conn, raw_email.strip().lower())
    if (
        account is not None
        and account.email != DEMO_EMAIL  # its password is public and fixed
        and account.deletion_requested_at is None
        and repository.emails_last_hour(conn, account.id, "reset_password") < RESET_LINKS_PER_HOUR
    ):
        token = new_token()
        repository.replace_token(
            conn, account.id, "reset_password", token_hash(token), RESET_LINK_LIFETIME
        )
        queue_email(
            conn,
            account.id,
            "reset_password",
            account.email,
            "Reset your App Tracker password",
            {"link": f"{get_settings().public_origin}/reset-password?token={token}"},
        )
    return RESET_REQUESTED


def reset_password(conn: Conn, token: str, new_password: str) -> None:
    """Use the link once, set the new password and sign out every device. Opening the link
    proves the inbox, so the email counts as confirmed too."""
    used = repository.use_token(conn, token_hash(token), "reset_password")
    account = repository.find_account_by_id(conn, used[0]) if used else None
    if account is None:
        raise ApiError(
            400, "invalid_link", "This link is invalid or has expired. Request a new one."
        )
    check_new_password(new_password, account.email)
    repository.replace_password_hash(conn, account.id, hash_password(new_password))
    repository.mark_email_verified(conn, account.id)
    repository.delete_all_sessions(conn, account.id)


# changing the password or the email (the current password is required)


def check_current_password(conn: Conn, user: CurrentUser, password: str) -> None:
    account = repository.find_account_by_id(conn, user.id)
    if account is None or not verify_password(account.password_hash, password):
        raise ApiError(403, "wrong_password", "Your current password is incorrect.")


def change_password(conn: Conn, user: CurrentUser, current: str, new_password: str) -> None:
    """Signs out every other device; this one stays signed in."""
    refuse_on_demo(user)
    check_current_password(conn, user, current)
    check_new_password(new_password, user.email)
    repository.replace_password_hash(conn, user.id, hash_password(new_password))
    repository.delete_all_sessions(conn, user.id, keep_session_id=user.session_id)


EMAIL_CHANGE_LIFETIME = "24 hours"
EMAIL_CHANGE_REQUESTED = "Check the new inbox: we've sent it a link to confirm the change."


def request_email_change(conn: Conn, user: CurrentUser, raw_email: str, password: str) -> str:
    """Send a confirmation link to the new address. If another account already uses it, nothing
    is sent but the answer is the same, so this can't be used to find out who has an account."""
    refuse_on_demo(user)
    check_current_password(conn, user, password)
    new_email = normalize_email(raw_email)
    if new_email == user.email:
        raise ApiError(422, "same_email", "That's already your email address.")
    if (
        repository.find_account(conn, new_email) is None
        and repository.emails_last_hour(conn, user.id, "change_email") < RESET_LINKS_PER_HOUR
    ):
        token = new_token()
        repository.replace_token(
            conn, user.id, "change_email", token_hash(token), EMAIL_CHANGE_LIFETIME, new_email
        )
        queue_email(
            conn,
            user.id,
            "change_email",
            new_email,
            "Confirm your new email for App Tracker",
            {"link": f"{get_settings().public_origin}/confirm-email-change?token={token}"},
        )
    return EMAIL_CHANGE_REQUESTED


def confirm_email_change(conn: Conn, token: str) -> None:
    """Use the link once and switch the address. The old address is told, in case it wasn't the
    owner's doing."""
    used = repository.use_token(conn, token_hash(token), "change_email")
    account = repository.find_account_by_id(conn, used[0]) if used else None
    if used is None or account is None or used[1] is None:
        raise ApiError(
            400, "invalid_link", "This link is invalid or has expired. Request a new one."
        )
    new_email = used[1]
    try:
        repository.change_email(conn, account.id, new_email)
    except errors.UniqueViolation as e:
        raise ApiError(409, "email_taken", "Another account uses this email now.") from e
    queue_email(
        conn,
        account.id,
        "email_change_notice",
        account.email,
        "Your App Tracker email was changed",
        {"new_email": new_email, "reset_link": f"{get_settings().public_origin}/forgot-password"},
    )


# the profile


def update_profile(conn: Conn, user: CurrentUser, changes: dict[str, object]) -> CurrentUser:
    """Name, phone, time zone and the reminder emails switch. Returns the updated user."""
    if changes:
        refuse_on_demo(user)
    if "time_zone" in changes:
        changes["time_zone"] = check_time_zone(str(changes["time_zone"]))
    if changes:
        repository.update_profile(conn, user.id, changes)
    return replace(user, **changes)  # type: ignore[arg-type]  # keys are profile fields


# signed-in devices


def list_sessions(conn: Conn, user: CurrentUser) -> list[SessionInfo]:
    """On the demo account, only this device: the others are other visitors (their address and
    browser are theirs)."""
    sessions = repository.list_sessions(conn, user.id)
    if is_demo(user):
        return [s for s in sessions if s.id == user.session_id]
    return sessions


def end_other_session(conn: Conn, user: CurrentUser, session_id: int) -> None:
    refuse_on_demo(user)
    if not repository.delete_user_session(conn, user.id, session_id):
        raise ApiError(404, "not_found", "This session doesn't exist.")


def end_all_sessions(conn: Conn, user: CurrentUser) -> None:
    """Every device, this one included."""
    refuse_on_demo(user)
    repository.delete_all_sessions(conn, user.id)


# account deletion, with a 7-day grace period (data-model.md, section 1)

GRACE_PERIOD = timedelta(days=7)


def request_deletion(conn: Conn, user: CurrentUser, password: str) -> datetime:
    """Start the grace period, sign out everywhere and send the notice. Returns the final date."""
    refuse_on_demo(user)
    check_current_password(conn, user, password)
    requested_at = one(repository.set_deletion_requested(conn, user.id, True))
    repository.delete_all_sessions(conn, user.id)
    final = requested_at + GRACE_PERIOD
    local = final.astimezone(zoneinfo.ZoneInfo(user.time_zone))
    queue_email(
        conn,
        user.id,
        "deletion_notice",
        user.email,
        "Your App Tracker account will be deleted",
        {
            "final_date": f"{local:%A, %B} {local.day}, {local.year}",
            "sign_in_link": f"{get_settings().public_origin}/sign-in",
        },
    )
    return final


def restore_account(conn: Conn, user: CurrentUser) -> CurrentUser:
    if user.deletion_requested_at is None:
        raise ApiError(409, "not_pending_deletion", "This account isn't being deleted.")
    repository.set_deletion_requested(conn, user.id, False)
    return replace(user, deletion_requested_at=None)


# housekeeping (run hourly by the worker)


def delete_expired(conn: Conn) -> dict[str, int]:
    """Delete what auth no longer needs. Returns how many rows went, per table."""
    return {
        "sessions": repository.delete_expired_sessions(conn),
        "auth_tokens": repository.delete_old_tokens(conn),
        "rate_limit_events": repository.delete_old_rate_limit_events(conn),
        "users": repository.delete_accounts_past_grace(conn),
    }
