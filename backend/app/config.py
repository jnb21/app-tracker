"""Settings read from environment variables, checked once at startup."""

from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import PostgresDsn, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# The shared demo account behind "Try the demo account" (app/demo/). Public on purpose: the
# sign-in page and the README show them. It can't change its password, email or profile.
DEMO_EMAIL = "demo@example.com"
DEMO_PASSWORD = "Demo-2027-tracker"  # noqa: S105  (public: shown on the sign-in page)

# The repo root's .env, shared with compose.yaml. In production there is no file:
# the values come from real environment variables.
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="APPTRACKER_",
        env_file=ENV_FILE,
        extra="ignore",
    )

    environment: Literal["development", "test", "production"] = "development"
    database_url: PostgresDsn
    # The address the browser app is served from. Requests that change data must come from it
    # (the Origin check against CSRF, decision 4). Production: https://apptracker.fyi
    public_origin: str = "http://localhost:5173"
    # How the worker delivers email (decision 5): "console" prints it; "resend" (Render) and "ses"
    # (AWS) send it.
    email_sender: Literal["console", "resend", "ses"] = "console"
    # The sender of every email. Resend and SES only send from a verified domain.
    email_from: str = "App Tracker <no-reply@apptracker.fyi>"
    resend_api_key: SecretStr | None = None
    # Run the worker in a thread of the API process, for hosts without a separate worker
    # (Render's free plan). Docker and AWS run it as its own container instead.
    worker_in_api: bool = False
    # The API's own public address, called every 10 minutes so a free host doesn't put it to sleep
    # (app/keep_awake.py). Empty: off.
    keep_awake_url: str | None = None
    # The agent that reads job postings (app/postings/agent.py). Without a key it's off, and links
    # are read from the page's own data only.
    anthropic_api_key: SecretStr | None = None
    agent_model: str = "claude-haiku-5-5"
    # The browser that opens pages drawn by a script (app/postings/browser.py). Needs both, and the
    # agent; without them such pages are reported as unreadable.
    cloudflare_account_id: str | None = None
    cloudflare_api_token: SecretStr | None = None
    # Search by meaning in job descriptions (app/embeddings.py): another token of the same account.
    # Without it, only exact words are searched.
    cloudflare_ai_token: SecretStr | None = None
    # Create the demo account at startup, and refill its sample data when visitors have deleted
    # most of it (app/demo/). Off in tests and by default.
    demo_account: bool = False

    @model_validator(mode="after")
    def resend_needs_a_key(self) -> Self:
        if self.email_sender == "resend" and not self.resend_api_key:
            raise ValueError("APPTRACKER_EMAIL_SENDER=resend needs APPTRACKER_RESEND_API_KEY")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment
