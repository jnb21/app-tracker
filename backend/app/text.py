"""Comparing texts: used to check that what Claude quotes is really in the source."""

import re


def words(text: str) -> str:
    """Lowercase words only, so punctuation and spacing don't matter when comparing."""
    return " ".join(re.findall(r"\w+", text.casefold()))
