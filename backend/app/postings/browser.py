"""Helper: open a page in a real browser, for sites that draw the posting with a script
(decision 13, phase 3).

The browser is Cloudflare's Browser Run: we send the link and get back the page's HTML once its
scripts have run. Strangers' scripts therefore never run on our server. It always says it's a bot,
and a site that refuses it is left alone.
"""

import json
import logging
import time
import urllib.error
import urllib.request

logger = logging.getLogger(__name__)

API = "https://api.cloudflare.com/client/v4/accounts/{account}/browser-run/content"
PAGE_TIMEOUT = 20  # seconds for the page to settle; after that, what's there is used
TIMEOUT = 40  # for the whole answer
MAX_BYTES = 6_000_000  # a page with everything its scripts added, inside JSON
MAX_WAIT = 12  # the free plan takes one request every 10 seconds


class RenderError(Exception):
    """The page couldn't be opened. The message is for the logs: never the token or the page."""


class CloudflareBrowser:
    def __init__(self, account: str, token: str, url: str = API) -> None:
        # Only https (http on this machine, for tests): urllib would also open file: URLs.
        if not url.startswith(("https://", "http://127.0.0.1:")):
            raise ValueError("CloudflareBrowser needs an https URL")
        self.url = url.format(account=account)
        self._token = token

    def render(self, page: str) -> str:
        """The HTML of `page` after its scripts ran."""
        try:
            answer = self._ask(page)
        except urllib.error.HTTPError as e:
            wait = e.headers.get("Retry-After") or ""
            # No Retry-After, or a long one: today's free time is used up.
            if e.code != 429 or not wait.isdigit() or int(wait) > MAX_WAIT:
                raise RenderError(f"Cloudflare HTTP {e.code}") from e
            time.sleep(int(wait))
            try:
                answer = self._ask(page)
            except urllib.error.HTTPError as again:
                raise RenderError(f"Cloudflare HTTP {again.code}, twice") from again

        try:
            data = json.loads(answer)
            html, status = data["result"], (data.get("meta") or {}).get("status", 200)
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            raise RenderError("Cloudflare's answer wasn't understood") from e
        if not isinstance(html, str):
            raise RenderError("Cloudflare's answer has no page")
        if status != 200:
            raise RenderError(f"the site answered {status} to the browser")
        return html

    def _ask(self, page: str) -> bytes:
        request = urllib.request.Request(  # noqa: S310  (the scheme is checked in __init__)
            self.url,
            method="POST",
            data=json.dumps(
                {
                    "url": page,
                    "gotoOptions": {"waitUntil": "networkidle2", "timeout": PAGE_TIMEOUT * 1000},
                    "bestAttempt": True,  # a page that never settles is still worth reading
                    "rejectResourceTypes": ["image", "media", "font"],
                }
            ).encode(),
            headers={
                "Authorization": f"Bearer {self._token}",
                "Content-Type": "application/json",
                "User-Agent": "apptracker",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310
                answer: bytes = response.read(MAX_BYTES + 1)
                logger.info(
                    "Browser time used: %s ms", response.headers.get("X-Browser-Ms-Used", "?")
                )
        except urllib.error.HTTPError:
            raise
        except OSError as e:  # no connection, DNS, a timeout (URLError is an OSError)
            raise RenderError(f"Cloudflare unreachable: {type(e).__name__}") from e
        if len(answer) > MAX_BYTES:
            raise RenderError("the page is too large")
        return answer
