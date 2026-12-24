"""Creates the FastAPI app. Each feature's routes are mounted here."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Literal

import psycopg
from fastapi import Depends, FastAPI, Request, Response
from psycopg_pool import PoolTimeout
from pydantic import BaseModel

from app.applications.routes import router as applications_router
from app.auth.dependencies import check_origin
from app.auth.routes import router as auth_router
from app.chat.assistant import Assistant
from app.chat.routes import router as chat_router
from app.chat.runner import ChatRunner
from app.claude import client_from
from app.config import get_settings
from app.db import Pool, get_pool, open_pool
from app.demo import service as demo_service
from app.email.worker import BackgroundWorker, sender_from
from app.embeddings import embedder_from
from app.errors import register_error_handlers
from app.events.routes import router as events_router
from app.jobsearch.routes import router as job_search_router
from app.keep_awake import KeepAwake
from app.keypoints.reader import KeyPointsReader
from app.keypoints.routes import router as key_points_router
from app.keypoints.runner import KeyPointsRunner
from app.migrate import migrate
from app.notes.routes import router as notes_router
from app.postings.importer import Importer, agent_from, browser_from
from app.postings.routes import router as postings_router
from app.profile.routes import router as profile_router
from app.searches.routes import router as searches_router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Runs once at startup (migrate, maybe the demo account, open the pool, start the
    posting importer, maybe start the worker and the keep-awake calls) and once at shutdown (stop
    them)."""
    settings = get_settings()
    database_url = str(settings.database_url)
    migrate(database_url)  # refuses to start if a migration fails or was edited
    if settings.demo_account:
        with psycopg.connect(database_url) as conn:  # commits on success
            demo_service.ensure_demo_account(conn)
    app.state.pool = open_pool(database_url)
    app.state.importer = Importer(app.state.pool, agent_from(settings), browser_from(settings))
    claude = client_from(settings)
    app.state.key_points = KeyPointsRunner(
        app.state.pool, KeyPointsReader(claude, settings.agent_model) if claude else None
    )
    app.state.embedder = embedder_from(settings)
    app.state.chat = ChatRunner(
        app.state.pool,
        Assistant(claude, settings.agent_model) if claude else None,
        app.state.embedder,
    )
    app.state.worker = None
    if settings.worker_in_api:
        app.state.worker = BackgroundWorker(database_url, sender_from(settings), app.state.embedder)
        app.state.worker.start()
    keep_awake = KeepAwake(settings.keep_awake_url) if settings.keep_awake_url else None
    if keep_awake:
        keep_awake.start()
    try:
        yield
    finally:
        if keep_awake:
            keep_awake.stop()
        if app.state.worker:
            app.state.worker.stop()
        app.state.importer.stop()  # these before the pool: they still have results to store
        app.state.key_points.stop()
        app.state.chat.stop()
        app.state.pool.close()


# check_origin runs before every route, so no route can forget the CSRF check.
app = FastAPI(title="App Tracker API", lifespan=lifespan, dependencies=[Depends(check_origin)])
register_error_handlers(app)
app.include_router(auth_router)
app.include_router(searches_router)
app.include_router(profile_router)
app.include_router(applications_router)
app.include_router(key_points_router)
app.include_router(job_search_router)
app.include_router(chat_router)
app.include_router(notes_router)
app.include_router(postings_router)
app.include_router(events_router)


class HealthResponse(BaseModel):
    status: Literal["ok", "unavailable"]
    database: Literal["ok", "unreachable"]
    # "separate": the worker runs in its own process (Docker, AWS), so this API can't see it.
    worker: Literal["ok", "stopped", "separate"]


@app.get("/api/health")
def health(
    pool: Annotated[Pool, Depends(get_pool)], request: Request, response: Response
) -> HealthResponse:
    in_api: BackgroundWorker | None = request.app.state.worker
    worker: Literal["ok", "stopped", "separate"] = (
        "separate" if in_api is None else "ok" if in_api.alive else "stopped"
    )
    try:
        with pool.connection(timeout=2) as conn:
            conn.execute("SELECT 1")
        database: Literal["ok", "unreachable"] = "ok"
    except psycopg.Error, PoolTimeout:
        database = "unreachable"
    healthy = database == "ok" and worker != "stopped"
    if not healthy:
        response.status_code = 503
    return HealthResponse(
        status="ok" if healthy else "unavailable", database=database, worker=worker
    )
