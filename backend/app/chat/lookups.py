"""Helper: what the assistant may look up (decision 17). Claude chooses a lookup and its filters;
the SQL is ours, only reads, and is always limited to the signed-in user."""

import logging
from collections import Counter
from collections.abc import Iterable
from datetime import date
from typing import Annotated

import anthropic
import psycopg
from anthropic.types import ToolParam
from psycopg_pool import PoolTimeout
from pydantic import BaseModel, Field, ValidationError

from app.applications import service as applications_service
from app.applications.schemas import Stage, WorkMode
from app.auth.models import CurrentUser
from app.chat import repository
from app.chat.models import FoundEvent
from app.db import Pool
from app.embeddings import Embedder
from app.errors import ApiError
from app.jobsearch import service as job_search_service

logger = logging.getLogger(__name__)

MAX_ROWS = 40  # applications listed; the counts always cover all of them
MAX_DESCRIPTION = 15_000  # characters


class FindApplications(BaseModel):
    """List and count the user's applications. Every filter that is set must match; leave the others
    null or empty. The total and the counts cover all matches, even when the list is cut. Use this
    for any question about how many, which ones, stages, dates or places, and for technologies or
    words mentioned in the descriptions: it checks every saved description, and shows
    the text around each mention."""

    company: Annotated[str | None, Field(description="Part of the company's name")]
    role: Annotated[str | None, Field(description="Part of the job title")]
    location: Annotated[str | None, Field(description="Part of the location, such as a city")]
    search: Annotated[
        str | None, Field(description='Part of the name of the job search, such as "Summer 2027"')
    ]
    stages: Annotated[list[Stage], Field(description="Any of these stages. Empty: all")]
    work_mode: WorkMode | None
    applied_from: date | None
    applied_to: date | None
    mentions: Annotated[
        list[str],
        Field(
            description="Words or short phrases to find in the job description, as they'd be "
            "written there. Singular and plural are the same. Some postings are in French: for "
            "ordinary words, add the French ones"
        ),
    ]
    mentions_all: Annotated[
        bool, Field(description="True: every one of the mentions. False: at least one")
    ]
    oldest_first: Annotated[
        bool, Field(description="True: the oldest applications first. False: the latest first")
    ]


class ReadApplication(BaseModel):
    """Read one application: its details, stage history, events and full job description. Use it for
    questions about one posting, such as its requirements or tasks."""

    application_id: Annotated[int, Field(description="An id given by another tool")]


class SearchDescriptions(BaseModel):
    """Find the passages of the job descriptions closest in meaning to a text, in any language. Use
    it when the words of the posting can't be guessed, such as "good for someone who likes
    teaching". It returns the closest passages, not all of them, and always some, even if none
    really fits: judge them yourself, and never count with it."""

    text: Annotated[str, Field(description="What to look for, as a short phrase")]


class FindEvents(BaseModel):
    """List the user's interviews, online assessments, deadlines and other events, by day."""

    first_day: date | None
    last_day: date | None


TOOLS: dict[str, type[BaseModel]] = {
    "find_applications": FindApplications,
    "read_application": ReadApplication,
    "search_descriptions": SearchDescriptions,
    "find_events": FindEvents,
}


def tool(name: str, arguments: type[BaseModel]) -> ToolParam:
    schema = anthropic.transform_schema(arguments)
    schema.pop("description", None)
    return {
        "name": name,
        "description": " ".join((arguments.__doc__ or "").split()),
        "strict": True,
        "input_schema": schema,
    }


TOOL_PARAMS = [tool(name, arguments) for name, arguments in TOOLS.items()]


class Lookups:
    """The lookups of one question. Remembers the applications they showed."""

    def __init__(
        self, pool: Pool, user: CurrentUser, embedder: Embedder | None, today: date
    ) -> None:
        self.pool = pool
        self.user = user
        self.embedder = embedder
        self.today = today  # in the user's time zone
        self.seen: set[int] = set()

    def run(self, name: str, arguments: object) -> tuple[str, bool]:
        """What to tell Claude, and whether it's an error. Never raises for a bad request or a slow
        database: Claude can try something else, or say it couldn't look."""
        try:
            request = TOOLS[name].model_validate(arguments)
            match request:
                case FindApplications():
                    return self.find_applications(request), False
                case ReadApplication():
                    return self.read_application(request.application_id), False
                case SearchDescriptions():
                    return self.search_descriptions(request.text), False
                case FindEvents():
                    return self.find_events(request.first_day, request.last_day), False
        except KeyError:
            return "There is no such tool.", True
        except ValidationError as e:
            problems = "; ".join(f"{p['loc']}: {p['msg']}" for p in e.errors())
            return f"These arguments aren't valid: {problems}", True
        except ApiError:
            return "No application has this id.", True
        except (psycopg.Error, PoolTimeout) as e:
            logger.warning("A lookup of the chat failed: %s", type(e).__name__)
            return "This lookup failed.", True
        raise AssertionError(name)  # every tool is handled above

    def find_applications(self, f: FindApplications) -> str:
        texts = {"company": f.company, "role": f.role, "location": f.location, "search": f.search}
        with self.pool.connection() as conn:
            repository.be_read_only(conn)
            found = repository.find_applications(
                conn, self.user.id, self.user.time_zone,
                contains={name: t.strip() for name, t in texts.items() if t and t.strip()},
                stages=list(f.stages), work_mode=f.work_mode, applied_from=f.applied_from,
                applied_to=f.applied_to, mentions=[m.strip() for m in f.mentions if m.strip()][:20],
                mentions_all=f.mentions_all, oldest_first=f.oldest_first,
            )  # fmt: skip
        if not found:
            return "Total: 0"
        lines = [
            f"Total: {len(found)}",
            f"By stage: {counts(a.stage for a in found)}",
            f"By search: {counts(a.search_name for a in found)}",
            f"Without a saved description: {sum(not a.has_description for a in found)}",
            "id | company | role | search | stage (since) | applied on | location | work mode",
        ]
        for a in found[:MAX_ROWS]:
            self.seen.add(a.id)
            stage = f"{a.stage} ({self.ago(a.stage_since)})"
            applied = self.ago(a.applied_on) if a.applied_on else "-"
            cells = (a.id, a.company, a.role, a.search_name, stage, applied, a.location or "-",
                     a.work_mode or "-")  # fmt: skip
            lines.append(" | ".join(map(str, cells)))
            lines += [f"  mentioned in: {' '.join(e.split())}" for e in dict.fromkeys(a.excerpts)]
        if len(found) > MAX_ROWS:
            lines.append(f"… and {len(found) - MAX_ROWS} more, not listed")
        return "\n".join(lines)

    def ago(self, day: date) -> str:
        """Worked out here: Claude makes mistakes when it counts days."""
        days = (self.today - day).days
        return f"{day}, {days} days ago" if days > 0 else str(day)

    def read_application(self, application_id: int) -> str:
        if not 0 < application_id < 2**63:
            return "No application has this id."
        with self.pool.connection() as conn:
            repository.be_read_only(conn)
            a = applications_service.get_application(conn, self.user, application_id)
            moves = repository.moves(conn, self.user.id, application_id)
            events = repository.find_events(
                conn, self.user.id, self.user.time_zone, None, None, application_id
            )
        self.seen.add(a.id)
        description = a.job_description or "none saved"
        if len(description) > MAX_DESCRIPTION:
            description = description[:MAX_DESCRIPTION] + "\n[cut here: the rest is too long]"
        applied = self.ago(a.applied_on) if a.applied_on else "not yet"
        history = ", ".join(f"{m.to_stage} on {m.happened_on}" for m in moves)
        return "\n".join(
            [
                f"id {a.id}: {a.company}, {a.role}",
                f"Location: {a.location or 'unknown'}. Work mode: {a.work_mode or 'unknown'}.",
                f"Stage: {a.stage}. Applied on: {applied}. History: {history}.",
                "Events: " + ("; ".join(map(describe, events)) or "none"),
                f"<job_description>\n{description}\n</job_description>",
            ]
        )

    def search_descriptions(self, text: str) -> str:
        text = text.strip()[:300]
        if not text:
            return "Nothing to look for."
        vector = job_search_service.vector_of(text, self.embedder)  # before taking a connection
        with self.pool.connection() as conn:
            repository.be_read_only(conn)
            passages = job_search_service.best(conn, self.user.id, None, text, vector)
        if not passages:
            return "No job description is saved."
        self.seen.update(p.application_id for p in passages)
        return "\n\n".join(
            f"id {p.application_id}: {p.company}, {p.role} (stage: {p.stage})\n"
            f"<passage>\n{p.content}\n</passage>"
            for p in passages
        )

    def find_events(self, first: date | None, last: date | None) -> str:
        with self.pool.connection() as conn:
            repository.be_read_only(conn)
            events = repository.find_events(conn, self.user.id, self.user.time_zone, first, last)
        self.seen.update(e.application_id for e in events)
        return "\n".join(
            [f"Total: {len(events)}"]
            + [f"id {e.application_id}: {e.company}, {e.role}: {describe(e)}" for e in events]
        )


def counts(values: Iterable[str]) -> str:
    return ", ".join(f"{n} {value}" for value, n in Counter(values).most_common())


def describe(event: FoundEvent) -> str:
    title = f' "{event.title}"' if event.title else ""
    when = f"{event.day:%A} {event.day}" + (f" at {event.time}" if event.time else "")
    return f"{event.kind}{title} on {when} ({event.status})"
