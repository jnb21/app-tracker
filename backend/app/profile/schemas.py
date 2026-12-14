"""Request and response bodies: the API contract for the profile (decision 11)."""

from typing import Literal

from pydantic import BaseModel, Field

from app.auth.schemas import MeResponse
from app.searches.schemas import SearchResponse, Season


class OnboardingRequest(BaseModel):
    """The welcome survey: which version the user wants, and their first term."""

    mode: Literal["internship", "full_time"]
    term_season: Season
    term_year: int = Field(ge=2016, le=2100)


class OnboardingResponse(BaseModel):
    me: MeResponse
    search: SearchResponse
