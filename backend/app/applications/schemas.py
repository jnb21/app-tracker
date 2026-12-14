"""Request and response bodies: the API contract for applications (decision 11)."""

from datetime import date, datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, BeforeValidator, Field, StringConstraints, model_validator

from app.applications.models import Application, ApplicationSummary, StageChange

Stage = Literal[
    "saved", "applied", "online_assessment", "interviewing",
    "offer", "accepted", "rejected", "withdrawn",
]  # fmt: skip
WorkMode = Literal["remote", "hybrid", "onsite"]
# applied: newest applied date first, saved ones last. company: A to Z. activity: latest stage
# change first.
Sort = Literal["applied", "company", "activity"]


def blank_is_none(value: object) -> object:
    """An optional text field sent as "" or spaces means "not set"."""
    return None if isinstance(value, str) and not value.strip() else value


def text(max_length: int) -> object:
    return StringConstraints(strip_whitespace=True, min_length=1, max_length=max_length)


Company = Annotated[str, text(120)]
Role = Annotated[str, text(200)]
# The constraints sit on the str inside "| None", so None itself isn't measured.
Location = Annotated[Annotated[str, text(120)] | None, BeforeValidator(blank_is_none)]
PostingUrl = Annotated[
    Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=2048, pattern=r"^https?://\S+$")
    ]
    | None,
    BeforeValidator(blank_is_none),
]
JobDescription = Annotated[Annotated[str, text(50_000)] | None, BeforeValidator(blank_is_none)]


class CreateApplicationRequest(BaseModel):
    company: Company
    role: Role
    location: Location = None
    work_mode: WorkMode | None = None
    posting_url: PostingUrl = None
    job_description: JobDescription = None
    stage: Stage = "applied"
    applied_on: date | None = None  # defaults to today; always empty while the stage is "saved"
    confirm_duplicate: bool = False  # "Save anyway" after a possible_duplicate warning


class UpdateApplicationRequest(BaseModel):
    """Only the fields that are sent change; null clears an optional field. The stage moves
    through its own route, so the history stays complete."""

    company: Company | None = None
    role: Role | None = None
    location: Location = None
    work_mode: WorkMode | None = None
    posting_url: PostingUrl = None
    job_description: JobDescription = None
    applied_on: date | None = None

    @model_validator(mode="after")
    def required_fields_are_not_cleared(self) -> Self:
        for name in ("company", "role"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} can't be empty")
        return self


class ApplicationResponse(BaseModel):
    id: int
    search_id: int
    company: str
    role: str
    location: str | None
    work_mode: str | None
    posting_url: str | None
    job_description: str | None
    stage: str
    stage_changed_at: datetime
    applied_on: date | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, application: Application) -> Self:
        return cls(**vars(application))


class ApplicationSummaryResponse(BaseModel):
    """A row of the list: everything but the job description."""

    id: int
    search_id: int
    company: str
    role: str
    location: str | None
    work_mode: str | None
    posting_url: str | None
    stage: str
    stage_changed_at: datetime
    applied_on: date | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, row: ApplicationSummary) -> Self:
        fields = vars(row).copy()
        del fields["cursor_value"]
        return cls(**fields)


class ApplicationPage(BaseModel):
    applications: list[ApplicationSummaryResponse]
    next_cursor: str | None  # pass it back as ?cursor= for the next page; null on the last one


class MoveStageRequest(BaseModel):
    stage: Stage
    happened_on: date | None = None  # defaults to the user's today; never in the future


class CorrectDateRequest(BaseModel):
    happened_on: date


class StageChangeResponse(BaseModel):
    id: int
    from_stage: str | None  # null on the first row, when the application was added
    to_stage: str
    happened_on: date
    recorded_at: datetime

    @classmethod
    def of(cls, change: StageChange) -> Self:
        return cls(
            id=change.id,
            from_stage=change.from_stage,
            to_stage=change.to_stage,
            happened_on=change.happened_on,
            recorded_at=change.recorded_at,
        )


class BulkRequest(BaseModel):
    """Several applications at once (all or nothing)."""

    ids: list[Annotated[int, Field(ge=1, le=2**63 - 1)]] = Field(min_length=1, max_length=200)
    action: Literal["move", "delete"]
    stage: Stage | None = None  # required for "move"
    happened_on: date | None = None

    @model_validator(mode="after")
    def move_needs_a_stage(self) -> Self:
        if self.action == "move" and self.stage is None:
            raise ValueError("a move needs a stage")
        return self


class BulkResponse(BaseModel):
    changed: int


class SummaryResponse(BaseModel):
    total: int
    counts: dict[str, int]  # every stage, zeros included
    no_response: list[ApplicationSummaryResponse]  # "applied", unchanged for 30+ days, oldest first
