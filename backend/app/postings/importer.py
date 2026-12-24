"""Helper: reads posting pages in a few background threads, so a slow page never makes a request
wait or hold a database connection (decision 13)."""

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import cast

from fastapi import Request

from app.db import Pool
from app.postings import fetcher, service
from app.postings.extract import extract

logger = logging.getLogger(__name__)

THREADS = 4


class Importer:
    def __init__(self, pool: Pool) -> None:
        self.pool = pool
        self.executor = ThreadPoolExecutor(THREADS, thread_name_prefix="importer")

    def submit(self, posting_id: int, url: str) -> None:
        self.executor.submit(self.run, posting_id, url)

    def run(self, posting_id: int, url: str) -> None:
        """Read the page, then store what was found. Never raises: nobody waits for this thread,
        so an error would vanish. An import that can't even be marked failed (the database is
        down) is treated as lost after service.IMPORT_TIMEOUT."""
        try:
            try:
                found = extract(fetcher.fetch(url))
                with self.pool.connection() as conn:
                    service.finish_import(conn, posting_id, found)
            except fetcher.FetchError as e:
                # The reason goes to the log only: telling the user "that address is private"
                # would help someone probe our network.
                logger.info("Import %s couldn't fetch its page: %s", posting_id, e)
                self.fail(posting_id, "page_unavailable")
            except Exception:
                logger.exception("Import %s stopped on an error", posting_id)
                self.fail(posting_id, "interrupted")
        except Exception:
            logger.exception("Import %s couldn't be marked failed", posting_id)

    def fail(self, posting_id: int, failure: str) -> None:
        with self.pool.connection() as conn:
            service.fail_import(conn, posting_id, failure)

    def stop(self) -> None:
        """Finish the pages being read; drop the ones still waiting (they become lost)."""
        self.executor.shutdown(wait=True, cancel_futures=True)


def get_importer(request: Request) -> Importer:
    return cast(Importer, request.app.state.importer)
