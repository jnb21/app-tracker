"""HTTP routes for the profile. Each one reads the request, calls service.py, and shapes the
response (decision 11)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response
from psycopg import Connection
from psycopg.rows import TupleRow

from app.auth import service as auth_service
from app.auth.cookies import clear_session_cookie
from app.auth.dependencies import current_user
from app.auth.models import CurrentUser
from app.auth.schemas import MeResponse, MessageResponse
from app.db import get_db
from app.profile import service
from app.profile.schemas import (
    ChangeEmailRequest,
    ChangePasswordRequest,
    DeleteAccountRequest,
    DeletionResponse,
    OnboardingRequest,
    OnboardingResponse,
    SessionResponse,
    UpdateProfileRequest,
)
from app.searches.schemas import SearchResponse

router = APIRouter(prefix="/api")

Db = Annotated[Connection[TupleRow], Depends(get_db)]
User = Annotated[CurrentUser, Depends(current_user)]
Id = Annotated[int, Path(ge=1, le=2**63 - 1)]


@router.post("/me/onboarding")
def onboard(body: OnboardingRequest, user: User, db: Db) -> OnboardingResponse:
    user, search = service.onboard(db, user, body)
    return OnboardingResponse(me=MeResponse.of(user), search=SearchResponse.of(search))


@router.patch("/me")
def update_profile(body: UpdateProfileRequest, user: User, db: Db) -> MeResponse:
    return MeResponse.of(service.update_profile(db, user, body))


@router.post("/me/password")
def change_password(body: ChangePasswordRequest, user: User, db: Db) -> MessageResponse:
    """Needs the current password. Every other device is signed out."""
    auth_service.change_password(db, user, body.current_password, body.new_password)
    return MessageResponse(message="Your password was changed.")


@router.post("/me/email", status_code=202)
def change_email(body: ChangeEmailRequest, user: User, db: Db) -> MessageResponse:
    """Needs the current password. A link goes to the new address; the change happens when it's
    opened (POST /auth/confirm-email-change)."""
    return MessageResponse(
        message=auth_service.request_email_change(db, user, body.new_email, body.password)
    )


@router.get("/me/sessions")
def list_sessions(user: User, db: Db) -> list[SessionResponse]:
    """Signed-in devices, most recently used first."""
    return [SessionResponse.of(s, user.session_id) for s in auth_service.list_sessions(db, user)]


@router.delete("/me/sessions/{session_id}", status_code=204)
def end_session(session_id: Id, user: User, db: Db, response: Response) -> None:
    """Sign out one device. Ending this device's own session also clears its cookie."""
    auth_service.end_other_session(db, user, session_id)
    if session_id == user.session_id:
        clear_session_cookie(response)


@router.post("/me/sessions/revoke-all", status_code=204)
def end_all_sessions(user: User, db: Db, response: Response) -> None:
    """Sign out every device, this one included."""
    auth_service.end_all_sessions(db, user)
    clear_session_cookie(response)


@router.delete("/me", status_code=202)
def delete_account(
    body: DeleteAccountRequest, user: User, db: Db, response: Response
) -> DeletionResponse:
    """Start the 7-day grace period (needs the password). Signing in again before then allows
    restoring the account."""
    final = service.request_deletion(db, user, body.password)
    clear_session_cookie(response)
    return DeletionResponse(deletion_due_at=final)


@router.post("/me/restore")
def restore_account(user: User, db: Db) -> MeResponse:
    return MeResponse.of(service.restore_account(db, user))
