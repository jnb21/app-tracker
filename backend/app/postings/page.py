"""Helper: turn a page into numbered lines for the agent (decision 13).

The agent answers with line numbers instead of retyping the posting: our code then copies those
lines, so a description can't be reworded or invented, and long ones cost almost nothing.

Many job sites draw the posting with a script, so it isn't in the visible text but in data inside
a <script>. Both are read: first the visible text, then every text found in the scripts' data.
"""

import json
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urldefrag, urljoin

# About 60,000 tokens at most: one page stays well under Claude Haiku 5.5's 100,000-token limit,
# above which it costs five times more.
MAX_CHARACTERS = 120_000
MAX_LINE = 5_000
MAX_LINKS = 40

HIDDEN = {"script", "style", "noscript", "template", "svg"}
BREAKS = {"address", "article", "br", "dd", "div", "dt", "footer", "h1", "h2", "h3", "h4", "h5",
          "h6", "header", "li", "main", "nav", "ol", "option", "p", "section", "table", "td",
          "th", "title", "tr", "ul"}  # fmt: skip
# Where a script may hold data: x = {...}, JSON.parse("{..."), push([...]).
DATA_START = re.compile(r"[=(]\s{0,20}(?=[\[{]|\"\s{0,20}[\[{])")
# A page could be made to look like it holds data a million times, each one slow to refuse.
MAX_ATTEMPTS = 3_000
UNREADABLE = (ValueError, RecursionError)  # not JSON, or nested too deep
TAGS = re.compile(r"</?[a-zA-Z][^<>]*>")  # no "<" inside: keeps it linear


@dataclass(frozen=True)
class Line:
    text: str
    label: str = ""  # the name of the field it came from, for text found in a script's data

    @property
    def size(self) -> int:
        return len(self.text) + len(self.label) + 8  # 8: about what its number adds


class _Parser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.text: list[str] = []
        self.scripts: list[str] = []
        self.hidden: str | None = None  # the hidden element we're in

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.hidden:
            return
        if tag in HIDDEN:
            self.hidden = tag
            if tag == "script":
                self.scripts.append("")
        elif tag in BREAKS:
            self.text.append("\n")
        elif tag == "meta":
            values = {k: v or "" for k, v in attrs}
            name = values.get("property") or values.get("name") or ""
            if name.lower() in ("description", "og:title", "og:description", "og:site_name"):
                self.text.append(f"\n{values.get('content', '')}\n")

    def handle_endtag(self, tag: str) -> None:
        if tag == self.hidden:
            self.hidden = None
        elif not self.hidden and tag in BREAKS:
            self.text.append("\n")

    def handle_data(self, data: str) -> None:
        if self.hidden == "script":
            self.scripts[-1] += data
        elif not self.hidden:
            self.text.append(data)


def split(text: str) -> list[str]:
    """Lines with their spaces tidied, without the blank ones."""
    return [line for line in (" ".join(raw.split()) for raw in text.splitlines()) if line]


def _visible(html: str) -> tuple[list[str], list[str]]:
    parser = _Parser()
    parser.feed(html)
    parser.close()
    return split("".join(parser.text)), parser.scripts


def _script_data(script: str) -> list[Any]:
    """Every JSON value found in a script: all of it, or the ones assigned or passed to a call."""
    try:
        return [json.loads(script)]
    except UNREADABLE:
        pass
    decoder, found, position = json.JSONDecoder(), [], 0
    for _ in range(MAX_ATTEMPTS):
        match = DATA_START.search(script, position)
        if match is None:
            break
        try:
            value, position = decoder.raw_decode(script, match.end())
        except UNREADABLE:
            position = match.end()
        else:
            found.append(value)
    return found


def _texts(value: Any, label: str = "", depth: int = 0) -> list[Line]:
    """Every text inside a JSON value, with the name of its field."""
    if depth > 40:  # no real page nests this deep: stop before Python's own limit
        return []
    if isinstance(value, dict):
        return [line for key, item in value.items() for line in _texts(item, key, depth + 1)]
    if isinstance(value, list):
        return [line for item in value for line in _texts(item, label, depth + 1)]
    if not isinstance(value, str):
        return []
    if value.lstrip()[:1] in ("{", "["):  # JSON inside a JSON string
        try:
            return _texts(json.loads(value), label, depth + 1)
        except UNREADABLE:
            pass
    if TAGS.search(value):
        value = "\n".join(_visible(value)[0])
    return [Line(text, label) for text in split(value) if _readable(text)]


def _readable(text: str) -> bool:
    """Not an address, an id or a code: those have no spaces but many characters."""
    return " " in text or (len(text) <= 40 and not text.startswith(("http", "/")))


def read_lines(html: str, room: int = MAX_CHARACTERS) -> list[Line]:
    """The page's text, then the texts in its scripts' data (each one once), up to `room`
    characters."""
    visible, scripts = _visible(html)
    data = [line for s in scripts for value in _script_data(s) for line in _texts(value)]
    kept, size = [], 0
    for full in [*(Line(text) for text in visible), *dict.fromkeys(data)]:
        line = Line(full.text[:MAX_LINE], full.label)
        size += line.size
        if size > room:
            break
        kept.append(line)
    return kept


class _LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.frames: list[str] = []
        self.links: list[list[str]] = []  # [address, text]
        self.in_link = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {k: v or "" for k, v in attrs}
        if tag == "iframe" and values.get("src"):
            self.frames.append(values["src"])
        elif tag == "a" and values.get("href"):
            self.links.append([values["href"], ""])
            self.in_link = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "a":
            self.in_link = False

    def handle_data(self, data: str) -> None:
        if self.in_link:
            self.links[-1][1] += data


def read_links(html: str, base: str) -> dict[str, str]:
    """The page's links and their text: frames first, since a job board often sits in one."""
    parser = _LinkParser()
    parser.feed(html)
    found: dict[str, str] = {}
    for address, text in [*([frame, "frame"] for frame in parser.frames), *parser.links]:
        try:
            link = urldefrag(urljoin(base, address.strip())).url
        except ValueError:
            continue
        if link.startswith(("http://", "https://")) and link != base and " " not in link:
            found.setdefault(link, " ".join(text.split())[:80])
        if len(found) == MAX_LINKS:
            break
    return found
