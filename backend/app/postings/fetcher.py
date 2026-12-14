"""Helper: fetch a job posting page without letting a user aim the server at internal addresses.

A posting link is untrusted input. Without these checks it could point the server at
http://169.254.169.254/ (cloud credentials), localhost or the private network (SSRF):
- only http and https, only ports 80 and 443, no credentials in the URL;
- every address the host resolves to must be public, and the connection goes to that exact
  address, so DNS can't swap in a private one after the check (rebinding);
- at most 3 redirects, each checked the same way;
- 10 seconds and 2 MB at most, HTML only.
"""

import http.client
import ipaddress
import socket
import ssl
import time
from urllib.parse import urljoin, urlsplit

TIMEOUT_SECONDS = 10
MAX_BYTES = 2_000_000
MAX_REDIRECTS = 3
ALLOWED_PORTS = {80, 443}
USER_AGENT = "AppTrackerBot/1.0 (+https://apptracker.fyi)"


class FetchError(Exception):
    """The page can't be fetched, or isn't allowed to be. The message is for the logs."""


def is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])  # drop an IPv6 scope id
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped  # ::ffff:127.0.0.1 is 127.0.0.1
    return ip.is_global


def resolve_public(host: str, port: int) -> str:
    """One public address of `host`. Refuses if any of its addresses isn't public."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as e:
        raise FetchError(f"can't resolve {host}") from e
    addresses = sorted({str(info[4][0]) for info in infos})
    if not addresses or not all(is_public(a) for a in addresses):
        raise FetchError(f"{host} isn't a public address")
    return addresses[0]


class _PinnedHTTP(http.client.HTTPConnection):
    """Connects to an address checked in advance, while sending the real host name."""

    def __init__(self, host: str, address: str, port: int) -> None:
        super().__init__(host, port, timeout=TIMEOUT_SECONDS)
        self.address = address

    def connect(self) -> None:
        self.sock = socket.create_connection((self.address, self.port), TIMEOUT_SECONDS)


class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host: str, address: str, port: int) -> None:
        self.tls = ssl.create_default_context()
        super().__init__(host, port, timeout=TIMEOUT_SECONDS, context=self.tls)
        self.address = address

    def connect(self) -> None:
        sock = socket.create_connection((self.address, self.port), TIMEOUT_SECONDS)
        self.sock = self.tls.wrap_socket(sock, server_hostname=self.host)  # checks the cert


def fetch(url: str) -> str:
    """The HTML of the page at `url`, following up to MAX_REDIRECTS redirects."""
    deadline = time.monotonic() + TIMEOUT_SECONDS
    for _ in range(MAX_REDIRECTS + 1):
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise FetchError("only http and https links")
        if parts.username or parts.password:
            raise FetchError("no credentials in links")
        try:
            port = parts.port or (443 if parts.scheme == "https" else 80)
        except ValueError as e:
            raise FetchError("bad port") from e
        if port not in ALLOWED_PORTS:
            raise FetchError(f"port {port} isn't allowed")

        address = resolve_public(parts.hostname, port)
        pinned = _PinnedHTTPS if parts.scheme == "https" else _PinnedHTTP
        conn = pinned(parts.hostname, address, port)
        target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        try:
            conn.request("GET", target, headers={"User-Agent": USER_AGENT, "Accept": "text/html"})
            response = conn.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                location = response.getheader("Location")
                if not location:
                    raise FetchError("redirect without a location")
                url = urljoin(url, location)
                continue
            if response.status != 200:
                raise FetchError(f"status {response.status}")
            if "html" not in (response.getheader("Content-Type") or ""):
                raise FetchError("not an HTML page")
            body = _read_limited(response, deadline)
            charset = response.headers.get_content_charset() or "utf-8"
            try:
                return body.decode(charset, errors="replace")
            except LookupError:
                return body.decode("utf-8", errors="replace")
        except (OSError, http.client.HTTPException) as e:
            raise FetchError(f"fetch failed: {e}") from e
        finally:
            conn.close()
    raise FetchError("too many redirects")


def _read_limited(response: http.client.HTTPResponse, deadline: float) -> bytes:
    """Read at most MAX_BYTES before the deadline: a slow or endless page can't hold us."""
    chunks, size = [], 0
    while chunk := response.read(64 * 1024):
        size += len(chunk)
        if size > MAX_BYTES:
            raise FetchError("page too large")
        if time.monotonic() > deadline:
            raise FetchError("page too slow")
        chunks.append(chunk)
    return b"".join(chunks)
