"""Helper: finds key points in background threads, so no request or database connection waits for
Claude."""

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import cast

from fastapi import Request

from app.db import Pool
from app.keypoints import service
from app.keypoints.reader import KeyPointsReader, Result

logger = logging.getLogger(__name__)

THREADS = 2


class KeyPointsRunner:
    def __init__(self, pool: Pool, reader: KeyPointsReader | None) -> None:
        self.pool = pool
        self.reader = reader  # null without an API key: there are no key points
        self.executor = ThreadPoolExecutor(THREADS, thread_name_prefix="key-points")

    def submit(self, points_id: int, description: str) -> None:
        self.executor.submit(self.run, points_id, description)

    def run(self, points_id: int, description: str) -> None:
        """Never raises: nobody waits for this thread, so an error would vanish."""
        try:
            try:
                result = self.reader.read(description) if self.reader else Result()
            except Exception:
                logger.exception("Key points %s stopped on an error", points_id)
                result = Result()
            with self.pool.connection() as conn:
                service.finish(conn, points_id, result)
        except Exception:
            logger.exception("Key points %s couldn't be stored", points_id)

    def stop(self) -> None:
        self.executor.shutdown(wait=True, cancel_futures=True)


def get_runner(request: Request) -> KeyPointsRunner:
    return cast(KeyPointsRunner, request.app.state.key_points)
