"""Request and response bodies: the API contract for autofill (decision 11)."""

from typing import Annotated

from pydantic import BaseModel, StringConstraints

Url = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=2048, pattern=r"^https?://\S+$")
]


class PreviewRequest(BaseModel):
    url: Url


class PreviewResponse(BaseModel):
    """What the page told us. Any field can be null: the form shows what was found and the user
    fills in the rest."""

    posting_url: str
    company: str | None
    role: str | None
    location: str | None
    work_mode: str | None
    job_description: str | None
