"""The Claude client, for the features that use it. Without a key they're off."""

import anthropic

from app.config import Settings

TIMEOUT = 30  # seconds for one answer


def client_from(settings: Settings) -> anthropic.Anthropic | None:
    if not settings.anthropic_api_key:
        return None
    return anthropic.Anthropic(
        api_key=settings.anthropic_api_key.get_secret_value(), timeout=TIMEOUT, max_retries=1
    )
