"""Helper: reads posting pages in a few background threads, so a slow page never makes a request
wait or hold a database connection (decision 13). The page's own data comes first; the agent reads
the page when that isn't enough."""

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import cast

import anthropic
from fastapi import Request

from app.config import Settings
from app.db import Pool
from app.postings import fetcher, service
from app.postings.agent import STEP_TIMEOUT, PostingAgent
from app.postings.extract import extract
from app.postings.schemas import ExtractedPosting, Failure

logger = logging.getLogger(__name__)

THREADS = 4


class Importer:
    def __init__(self, pool: Pool, agent: PostingAgent | None) -> None:
        self.pool = pool
        self.agent = agent  # null without an API key: imports then use the page's own data only
        self.executor = ThreadPoolExecutor(THREADS, thread_name_prefix="importer")

    def submit(self, posting_id: int, url: str) -> None:
        self.executor.submit(self.run, posting_id, url)

    def run(self, posting_id: int, url: str) -> None:
        """Read the page, then store what was found. Never raises: nobody waits for this thread,
        so an error would vanish. An import that can't even be marked failed (the database is
        down) is treated as lost after service.IMPORT_TIMEOUT."""
        try:
            try:
                found = self.read(posting_id, url)
                if found is None:
                    self.fail(posting_id, "not_a_posting")
                    return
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

    def read(self, posting_id: int, url: str) -> ExtractedPosting | None:
        """What the page says, or null if it isn't a job posting. No connection is held while
        the page or the agent is being waited for."""
        html = fetcher.fetch(url)
        found = extract(html)
        if self.agent is None or not service.needs_agent(found):
            return found
        with self.pool.connection() as conn:
            allowed = service.start_agent_run(conn, posting_id)
        if not allowed:
            logger.warning("Import %s went without the agent: a limit was reached", posting_id)
            return found

        reading = self.agent.read(url, html)
        with self.pool.connection() as conn:
            service.record_usage(conn, posting_id, reading.input_tokens, reading.output_tokens)
        if reading.outcome == "posting" and reading.posting is not None:
            return service.combine(found, reading.posting)
        # The page's own JobPosting is better evidence than the agent's opinion.
        if found.source == "job_posting" or reading.outcome == "unfinished":
            return found
        # Not found's tags: on an empty page they hold the site's slogan, not the job.
        return reading.posting

    def fail(self, posting_id: int, failure: Failure) -> None:
        with self.pool.connection() as conn:
            service.fail_import(conn, posting_id, failure)

    def stop(self) -> None:
        """Finish the pages being read; drop the ones still waiting (they become lost)."""
        self.executor.shutdown(wait=True, cancel_futures=True)


def agent_from(settings: Settings) -> PostingAgent | None:
    if not settings.anthropic_api_key:
        return None
    client = anthropic.Anthropic(
        api_key=settings.anthropic_api_key.get_secret_value(), timeout=STEP_TIMEOUT, max_retries=1
    )
    return PostingAgent(client, settings.agent_model)


def get_importer(request: Request) -> Importer:
    return cast(Importer, request.app.state.importer)
