"""Turns texts into vectors that are close when the meanings are close (decision 15).

The model is bge-m3 on Cloudflare Workers AI. It's multilingual: a question in English finds a
posting in French. Changing the model means embedding every passage again.
"""

import json
import urllib.error
import urllib.request

from app.config import Settings

API = "https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/@cf/baai/bge-m3"
DIMENSIONS = 1024


class EmbeddingError(Exception):
    """The vectors couldn't be had. The message is for the logs: never the token or the texts."""


class Embedder:
    def __init__(self, account: str, token: str, url: str = API) -> None:
        # Only https (http on this machine, for tests): urllib would also open file: URLs.
        if not url.startswith(("https://", "http://127.0.0.1:")):
            raise ValueError("Embedder needs an https URL")
        self.url = url.format(account=account)
        self._token = token

    def embed(self, texts: list[str], timeout: float = 20) -> list[list[float]]:
        """One vector per text, in order."""
        request = urllib.request.Request(  # noqa: S310  (the scheme is checked in __init__)
            self.url,
            method="POST",
            data=json.dumps({"text": texts}).encode(),
            headers={
                "Authorization": f"Bearer {self._token}",
                "Content-Type": "application/json",
                "User-Agent": "apptracker",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
                vectors = json.loads(response.read())["result"]["data"]
                if len(vectors) != len(texts) or any(len(v) != DIMENSIONS for v in vectors):
                    raise ValueError
                return [[float(number) for number in vector] for vector in vectors]
        except urllib.error.HTTPError as e:  # 429: today's free allowance is used up
            raise EmbeddingError(f"Cloudflare HTTP {e.code}") from e
        except OSError as e:  # no connection, DNS, a timeout (URLError is an OSError)
            raise EmbeddingError(f"Cloudflare unreachable: {type(e).__name__}") from e
        except (ValueError, KeyError, TypeError) as e:
            raise EmbeddingError("Cloudflare's answer wasn't understood") from e


def embedder_from(settings: Settings) -> Embedder | None:
    if not settings.cloudflare_account_id or not settings.cloudflare_ai_token:
        return None
    return Embedder(settings.cloudflare_account_id, settings.cloudflare_ai_token.get_secret_value())
