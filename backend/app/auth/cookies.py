"""Helper: the session cookie (decision 4). Used only by routes and dependencies (HTTP)."""

from fastapi import Response

# "__Host-" makes browsers refuse the cookie unless it is Secure, has Path=/ and no Domain, so a
# subdomain such as beta.apptracker.fyi can never set or overwrite it.
COOKIE_NAME = "__Host-session"

PERSISTENT_COOKIE_SECONDS = 30 * 24 * 60 * 60  # "Keep me signed in"


def set_session_cookie(response: Response, token: str, persistent: bool) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=PERSISTENT_COOKIE_SECONDS if persistent else None,  # None: until the browser closes
        path="/",
        secure=True,
        httponly=True,
        samesite="lax",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME, path="/", secure=True, httponly=True, samesite="lax")
