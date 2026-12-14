"""Autofill: fetch a posting link and read its fields (lld.md, "Adding an application")."""

import logging

from app.errors import ApiError
from app.postings import fetcher
from app.postings.extract import Posting, extract

logger = logging.getLogger(__name__)


def preview(url: str) -> Posting:
    """422 posting_unavailable if the page can't be fetched or isn't allowed. The reason goes to
    the log only: telling the user "that address is private" would help someone probe."""
    try:
        html = fetcher.fetch(url)
    except fetcher.FetchError as e:
        logger.info("Autofill couldn't fetch a posting: %s", e)
        raise ApiError(
            422,
            "posting_unavailable",
            "We couldn't read that page. Fill in the details yourself.",
        ) from e
    return extract(html)
