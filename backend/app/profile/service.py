"""The rules for the profile: for now, the welcome survey (purpose.md, section 2).

The users table belongs to auth and searches to searches, so both are changed through their
service.py (lld.md, rule 4). The request's single transaction covers both: the survey is saved
and the first search exists, or neither.
"""

from psycopg import Connection
from psycopg.rows import TupleRow

from app.auth import service as auth_service
from app.auth.models import CurrentUser
from app.profile.schemas import OnboardingRequest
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
