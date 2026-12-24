"""Helper: splits a job description into passages small enough to be about one thing."""

import re

TARGET = 350  # characters. Longer ones mix subjects and are found less often (evals/)
LONGEST = 1_000  # a single sentence longer than this is cut

# Some sites give the whole description on one line: sentences are then all there is to go by.
SENTENCE_END = re.compile(r"(?<=[.!?;])\s+(?=[A-ZÀ-Þ0-9])")


def split(description: str) -> list[str]:
    """Passages in the description's order. Together they hold all of its text."""
    chunks: list[str] = []
    current = ""
    for line in filter(None, (" ".join(raw.split()) for raw in description.splitlines())):
        # A heading starts a new passage, so requirements and benefits aren't mixed.
        if is_heading(line) and len(current) > TARGET / 3:
            chunks.append(current)
            current = ""
        joiner = "\n"
        for piece in pieces(line):
            if current and len(current) + len(piece) > TARGET:
                chunks.append(current)
                current = ""
            current = f"{current}{joiner}{piece}" if current else piece
            joiner = " "
    return [*chunks, current] if current else chunks


def is_heading(line: str) -> bool:
    return len(line) <= 60 and line[0] not in "-•*" and line[-1] not in ".,;!?"


def pieces(line: str) -> list[str]:
    """The line's sentences, when it's too long to keep whole."""
    if len(line) <= TARGET:
        return [line]
    return [
        sentence[start : start + LONGEST].strip()
        for sentence in SENTENCE_END.split(line)
        for start in range(0, len(sentence), LONGEST)
        if sentence[start : start + LONGEST].strip()
    ]
