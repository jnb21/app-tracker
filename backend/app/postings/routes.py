"""HTTP routes for autofill. Each one reads the request, calls service.py, and shapes the
response (decision 11)."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.auth.dependencies import current_user
from app.auth.models import CurrentUser
from app.postings import service
from app.postings.schemas import PreviewRequest, PreviewResponse

router = APIRouter(prefix="/api")

User = Annotated[CurrentUser, Depends(current_user)]


@router.post("/postings/preview")
def preview(body: PreviewRequest, user: User) -> PreviewResponse:
    """Fetch a posting link and return the fields found, to fill the "add" form. Nothing is
    saved. Signed-in users only, so the fetcher isn't open to the world."""
    posting = service.preview(body.url)
    return PreviewResponse(
        posting_url=body.url,
        company=posting.company,
        role=posting.role,
        location=posting.location,
        work_mode=posting.work_mode,
        job_description=posting.description,
    )
