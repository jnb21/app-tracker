"""Settings read from environment variables, checked once at startup."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import PostgresDsn
from pydantic_settings import BaseSettings, SettingsConfigDict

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
    # How the worker delivers email (decision 5): "console" prints it, "ses" sends it (production).
    email_sender: Literal["console", "ses"] = "console"
    # The sender of every email. SES only sends from a verified domain or address.
    email_from: str = "App Tracker <no-reply@apptracker.fyi>"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment
