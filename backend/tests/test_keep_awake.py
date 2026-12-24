"""The thread that keeps the API awake on a free host, against a small local server."""

import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.keep_awake import EVERY_SECONDS, KeepAwake


class Site:
    """Answers with `status`, and says when it has been called `wanted` times."""

    def __init__(self) -> None:
        self.status = 200
        self.calls: list[str] = []
        self.wanted = 2
        self.called = threading.Event()
        site = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self.send_response(site.status)
                self.end_headers()
                site.calls.append(self.path)
                if len(site.calls) >= site.wanted:
                    site.called.set()

            def log_message(self, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/api/health"


@pytest.fixture
def site() -> Iterator[Site]:
    site = Site()
    threading.Thread(target=site.server.serve_forever, daemon=True).start()
    yield site
    site.server.shutdown()
    site.server.server_close()


@pytest.mark.parametrize("status", [200, 503])  # an error answer doesn't end the thread
def test_it_calls_again_and_again_until_stopped(site: Site, status: int) -> None:
    site.status = status
    keep_awake = KeepAwake(site.url, every=0.01)

    keep_awake.start()
    assert site.called.wait(5)
    keep_awake.stop()
    keep_awake.thread.join(5)

    assert not keep_awake.thread.is_alive()
    assert set(site.calls) == {"/api/health"}


def test_an_unreachable_address_doesnt_raise() -> None:
    KeepAwake("http://127.0.0.1:1/api/health").ping()


def test_only_https_addresses_are_accepted() -> None:
    with pytest.raises(ValueError, match="https"):
        KeepAwake("file:///etc/passwd")


def test_it_calls_more_often_than_render_sleeps() -> None:
    assert EVERY_SECONDS < 15 * 60
