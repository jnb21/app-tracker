"""Request and response bodies: the API contract for autofill (decision 11), and the shape every
way of reading a posting must return (decision 13)."""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.postings.models import Posting

Url = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=2048, pattern=r"^https?://\S+$")
]
# Where the description came from. job_posting: the page's schema.org JobPosting. page_tags: only
# its title and preview tags. agent: read by the agent.
Source = Literal["job_posting", "page_tags", "agent"]
Failure = Literal["page_unavailable", "interrupted", "not_a_posting"]
DetailField = Literal["company", "role", "location", "work_mode", "job_description"]
# summary_only: there's some text, but not the whole posting.
DescriptionQuality = Literal["full", "summary_only", "missing"]


def text(max_length: int) -> object:
    return StringConstraints(strip_whitespace=True, min_length=1, max_length=max_length)


class ExtractedPosting(BaseModel):
    """What was read from a page. null means the page didn't say: never a guess.

    This checks the shape, not the truth: the user reviews the fields before saving.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    source: Source
    company: Annotated[str, text(120)] | None = None
    role: Annotated[str, text(200)] | None = None
    location: Annotated[str, text(120)] | None = None
    work_mode: Literal["remote", "hybrid", "onsite"] | None = None
    job_description: Annotated[str, text(50_000)] | None = None


class ImportRequest(BaseModel):
    url: Url


class PostingResponse(BaseModel):
    """An import. While it's pending, ask again; once ready, any field can still be null: the
    form shows what was found and the user fills in the rest."""

    id: int
    url: str
    status: Literal["pending", "ready", "failed"]
    failure: Failure | None  # only when failed
    company: str | None
    role: str | None
    location: str | None
    work_mode: str | None
    job_description: str | None
    missing: list[DetailField]  # empty unless ready
    description_quality: DescriptionQuality | None  # null unless ready

    @classmethod
    def of(
        cls, posting: Posting, missing: list[DetailField], quality: DescriptionQuality | None
    ) -> Self:
        return cls(**vars(posting), missing=missing, description_quality=quality)
