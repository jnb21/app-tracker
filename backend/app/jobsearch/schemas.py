"""Response bodies: the API contract for searching job descriptions (decision 11)."""

from typing import Self

from pydantic import BaseModel

from app.jobsearch.service import Found


class JobMatch(BaseModel):
    application_id: int
    company: str
    role: str
    stage: str
    passages: list[str]  # the best ones, best first


class JobSearchResponse(BaseModel):
    matches: list[JobMatch]  # best first
    by_meaning: bool  # false: only exact words were searched, as meaning wasn't available

    @classmethod
    def of(cls, found: Found) -> Self:
        matches: dict[int, JobMatch] = {}
        for p in found.passages:
            match = matches.setdefault(
                p.application_id,
                JobMatch(
                    application_id=p.application_id, company=p.company, role=p.role,
                    stage=p.stage, passages=[],
                ),
            )  # fmt: skip
            match.passages.append(p.content)
        return cls(matches=list(matches.values()), by_meaning=found.by_meaning)
