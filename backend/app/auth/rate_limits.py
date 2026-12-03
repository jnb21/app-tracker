"""Rate limits stored in rate_limit_events (data-model.md, section 4)."""

import ipaddress

from fastapi import Request
from psycopg import Connection
from psycopg.rows import TupleRow

from app.db import one
from app.errors import ApiError

SIGNUPS_PER_HOUR = 20

# Not a listening address: the shared bucket for client addresses that can't be read.
UNKNOWN_CLIENT = "0.0.0.0"  # noqa: S104

# How many sign-ups this network made in the last hour, and in how many seconds the oldest of
# them stops counting (the Retry-After value).
RECENT_SIGNUPS = """
    SELECT count(*),
           ceil(extract(epoch FROM min(created_at) + interval '1 hour' - now()))::int
    FROM rate_limit_events
    WHERE kind = 'signup' AND ip = %s::inet AND created_at > now() - interval '1 hour'
"""


def client_network(request: Request) -> str:
    """The address rate limits count by: the client's IPv4 address, or its IPv6 /64 block.

    One IPv6 user usually controls a whole /64, so counting single addresses would be easy to
    dodge. An address that can't be read falls into one shared bucket.
    """
    host = request.client.host if request.client else ""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return UNKNOWN_CLIENT
    if address.version == 6:
        return str(ipaddress.ip_network(f"{address}/64", strict=False))
    return str(address)


def check_signup_limit(conn: Connection[TupleRow], network: str) -> None:
    """Refuse with 429 once this network has made SIGNUPS_PER_HOUR sign-ups in the last hour."""
    count, retry_after = one(conn.execute(RECENT_SIGNUPS, (network,)).fetchone())
    if count >= SIGNUPS_PER_HOUR:
        raise ApiError(
            429,
            "rate_limited",
            "Too many sign-ups from your network. Try again later.",
            headers={"Retry-After": str(max(int(retry_after), 1))},
        )


def record_signup(conn: Connection[TupleRow], network: str) -> None:
    conn.execute("INSERT INTO rate_limit_events (kind, ip) VALUES ('signup', %s::inet)", (network,))
