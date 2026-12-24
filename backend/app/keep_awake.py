"""Keeps a free host from putting the API to sleep (decision 12).

Render's free plan stops a service after 15 minutes without a request from outside. This thread
calls the API's own public address every 10 minutes: the call leaves the server and comes back in
through Render, so it counts. It can't wake an API that already sleeps, because it sleeps too.
"""

import logging
import threading
import urllib.request

logger = logging.getLogger(__name__)

EVERY_SECONDS = 10 * 60
TIMEOUT = 30


class KeepAwake:
    def __init__(self, url: str, every: float = EVERY_SECONDS) -> None:
        # Only https (http on this machine, for tests): urllib would also open file: URLs.
        if not url.startswith(("https://", "http://127.0.0.1:")):
            raise ValueError("APPTRACKER_KEEP_AWAKE_URL needs an https URL")
        self.url = url
        self.every = every
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, name="keep-awake", daemon=True)

    def _run(self) -> None:
        while not self.stop_event.wait(self.every):  # wait first: starting is activity enough
            self.ping()

    def ping(self) -> None:
        """Never raises: one failed call must not end the thread."""
        request = urllib.request.Request(  # noqa: S310  (the scheme is checked in __init__)
            self.url, headers={"User-Agent": "apptracker"}
        )
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT):  # noqa: S310
                pass
        except Exception as e:
            logger.warning("The keep-awake call failed: %s", e)

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()  # a daemon thread: no need to wait for a call in progress
