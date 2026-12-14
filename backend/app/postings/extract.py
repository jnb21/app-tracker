"""Helper: read a posting's fields from its HTML, without AI.

Many job boards embed a schema.org JobPosting (JSON-LD) for search engines: that's the best
source. Otherwise the page's Open Graph tags and <title> give at least a role and a company.
"""

import json
from dataclasses import dataclass
from html import unescape
from html.parser import HTMLParser
from typing import Any

# The database's limits (applications table).
MAX = {"company": 120, "role": 200, "location": 120, "description": 50_000}


@dataclass(frozen=True)
class Posting:
    company: str | None
    role: str | None
    location: str | None
    work_mode: str | None
    description: str | None


class _PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.json_ld: list[str] = []
        self.meta: dict[str, str] = {}
        self.title = ""
        self._in: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {k: v or "" for k, v in attrs}
        if tag == "script" and values.get("type", "").lower() == "application/ld+json":
            self._in = "json_ld"
            self.json_ld.append("")
        elif tag == "title":
            self._in = "title"
        elif tag == "meta":
            key = values.get("property") or values.get("name")
            if key and "content" in values:
                self.meta.setdefault(key.lower(), values["content"])

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "title"):
            self._in = None

    def handle_data(self, data: str) -> None:
        if self._in == "json_ld":
            self.json_ld[-1] += data
        elif self._in == "title":
            self.title += data


class _TextParser(HTMLParser):
    """HTML description → plain text, keeping paragraphs and list items on their own lines."""

    BREAKS = {"br", "p", "div", "li", "ul", "ol", "h1", "h2", "h3", "h4", "tr"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self.BREAKS:
            self.parts.append("\n")
        if tag == "li":
            self.parts.append("- ")

    def handle_endtag(self, tag: str) -> None:
        if tag in self.BREAKS and tag != "li":  # the next item starts its own line
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def html_to_text(html: str) -> str:
    parser = _TextParser()
    parser.feed(html)
    lines = [" ".join(line.split()) for line in "".join(parser.parts).splitlines()]
    text, blank = [], False
    for line in lines:
        if line or not blank:
            text.append(line)
        blank = not line
    return "\n".join(text).strip()


def _clean(value: Any, field: str) -> str | None:
    if not isinstance(value, str):
        return None
    text = " ".join(unescape(value).split()) if field != "description" else value.strip()
    return text[: MAX[field]] or None


def _find_job_posting(data: Any) -> dict[str, Any] | None:
    """The first JobPosting in JSON-LD: a single object, a list, or inside an @graph."""
    if isinstance(data, list):
        for item in data:
            if found := _find_job_posting(item):
                return found
    elif isinstance(data, dict):
        kind = data.get("@type")
        kinds = kind if isinstance(kind, list) else [kind]
        if "JobPosting" in kinds:
            return data
        return _find_job_posting(data.get("@graph"))
    return None


def _name(value: Any) -> Any:
    return value.get("name") if isinstance(value, dict) else value


def _location(job: dict[str, Any]) -> str | None:
    places = job.get("jobLocation")
    place = places[0] if isinstance(places, list) and places else places
    address = place.get("address") if isinstance(place, dict) else None
    if isinstance(address, str):
        return address
    if not isinstance(address, dict):
        return None
    parts = [address.get("addressLocality"), address.get("addressRegion")]
    if not any(parts):
        parts = [_name(address.get("addressCountry"))]
    return ", ".join(p for p in parts if isinstance(p, str) and p.strip()) or None


def extract(html: str) -> Posting:
    page = _PageParser()
    page.feed(html)

    job = None
    for block in page.json_ld:
        try:
            job = _find_job_posting(json.loads(block))
        except ValueError:
            continue
        if job:
            break

    if job:
        location_type = str(job.get("jobLocationType", "")).upper()
        description = job.get("description")
        return Posting(
            company=_clean(_name(job.get("hiringOrganization")), "company"),
            role=_clean(job.get("title"), "role"),
            location=_clean(_location(job), "location"),
            work_mode="remote" if "TELECOMMUTE" in location_type else None,
            description=_clean(html_to_text(description), "description")
            if isinstance(description, str)
            else None,
        )

    return Posting(
        company=_clean(page.meta.get("og:site_name"), "company"),
        role=_clean(page.meta.get("og:title") or page.title, "role"),
        location=None,
        work_mode=None,
        description=_clean(
            page.meta.get("og:description") or page.meta.get("description"), "description"
        ),  # fmt: skip
    )
