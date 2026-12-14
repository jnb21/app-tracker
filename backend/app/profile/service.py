"""The rules for the profile: the welcome survey, the profile, and account deletion.

The users table belongs to auth and searches to searches, so both are changed through their
service.py (lld.md, rule 4). The request's single transaction covers both: the survey is saved
and the first search exists, or neither.
"""

from datetime import datetime

from psycopg import Connection
from psycopg.rows import TupleRow

from app.auth import service as auth_service
from app.auth.models import CurrentUser
from app.events import service as events_service
from app.profile.schemas import OnboardingRequest, UpdateProfileRequest
from app.searches import service as searches_service
from app.searches.models import Search
from app.searches.schemas import CreateSearchRequest


def onboard(
    conn: Connection[TupleRow], user: CurrentUser, body: OnboardingRequest
) -> tuple[CurrentUser, Search]:
    """Full-time isn't built yet: choosing it is saved (it shows the demand), and the user starts
    with an internship search like everyone else."""
    user = auth_service.complete_onboarding(conn, user, body.mode)
    search = searches_service.create_search(
        conn, user.id, CreateSearchRequest(term_season=body.term_season, term_year=body.term_year)
    )
    return user, search


def update_profile(
    conn: Connection[TupleRow], user: CurrentUser, body: UpdateProfileRequest
) -> CurrentUser:
    """A new time zone moves the pending reminders to the new local mornings."""
    changes = body.model_dump(include=body.model_fields_set)
    for required in ("time_zone", "reminder_emails"):
        if required in changes and changes[required] is None:
            del changes[required]  # null means "leave it"; these can't be empty
    updated = auth_service.update_profile(conn, user, changes)
    if updated.time_zone != user.time_zone:
        events_service.replan_user(conn, updated)
    return updated


def request_deletion(conn: Connection[TupleRow], user: CurrentUser, password: str) -> datetime:
    """Start the 7-day grace period: signed out everywhere, no more reminders."""
    final = auth_service.request_deletion(conn, user, password)
    events_service.cancel_user_reminders(conn, user.id)
    return final


def restore_account(conn: Connection[TupleRow], user: CurrentUser) -> CurrentUser:
    restored = auth_service.restore_account(conn, user)
    events_service.replan_user(conn, restored)
    return restored
