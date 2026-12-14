"""HTTP routes for the profile. Each one reads the request, calls service.py, and shapes the
response (decision 11)."""

from typing import Annotated

from fastapi import APIRouter, Depends
from psycopg import Connection
from psycopg.rows import TupleRow

from app.auth.dependencies import current_user
from app.auth.models import CurrentUser
from app.auth.schemas import MeResponse
from app.db import get_db
from app.profile import service
from app.profile.schemas import OnboardingRequest, OnboardingResponse
from app.searches.schemas import SearchResponse

router = APIRouter(prefix="/api")

Db = Annotated[Connection[TupleRow], Depends(get_db)]
User = Annotated[CurrentUser, Depends(current_user)]


@router.post("/me/onboarding")
def onboard(body: OnboardingRequest, user: User, db: Db) -> OnboardingResponse:
    user, search = service.onboard(db, user, body)
    return OnboardingResponse(me=MeResponse.of(user), search=SearchResponse.of(search))
