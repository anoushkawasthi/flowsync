"""Checks what a reply points to.

An ID has to be one that exists, a quote has to be in the text it's from, and a site has to be one that was found.
"""

import re
from collections.abc import Container
from typing import Literal
from urllib.parse import urlsplit

from ..settings import Settings

_SAME = {
    "'": "['‘’]",
    "‘": "['‘’]",
    "’": "['‘’]",
    '"': '["“”]',
    "“": '["“”]',
    "”": '["“”]',
    "-": "[-‐‑–—]",
    "‐": "[-‐‑–—]",
    "‑": "[-‐‑–—]",
    "–": "[-‐‑–—]",
    "—": "[-‐‑–—]",
}


def find_quote(words: str, text: str) -> str | None:
    """These words as they stand in the text, or None if they aren't there.

    Spaces, capitals and the style of quotation marks and dashes may differ. What comes back is always the text's own
    spelling. Half a word is no quote, and neither is one without a letter or digit.

    Input goes to Claude as JSON, so the words may also come back with the marks JSON puts in front of quotation marks.
    """
    return _find(words, text) or _find(words.replace('\\"', '"').replace("\\\\", "\\"), text)


def _find(words: str, text: str) -> str | None:
    words = words.strip()
    if not any(character.isalnum() for character in words):
        return None
    pattern = r"\s+".join("".join(_SAME.get(c, re.escape(c)) for c in word) for word in words.split())
    start = r"(?<!\w)" if re.match(r"\w", words[0]) else ""
    end = r"(?!\w)" if re.match(r"\w", words[-1]) else ""
    found = re.search(start + pattern + end, text, re.IGNORECASE)
    return found.group() if found else None


class Dropped(Settings):
    """Something a reply pointed to that isn't there."""

    kind: Literal["id", "quote", "site"]
    value: str


class Checker:
    """Handed to whoever reads a reply. What it can't find is counted in the call's trace."""

    def __init__(self) -> None:
        self.dropped: list[Dropped] = []
        self.pages: tuple[str, ...] = ()
        """The addresses that were found on the web for this reply."""

    def known(self, name: str, among: Container[str]) -> bool:
        """Whether this ID exists."""
        if name in among:
            return True
        self.dropped.append(Dropped(kind="id", value=name))
        return False

    def site(self, name: str) -> bool:
        """Whether a page of this site, such as `example.com`, was found."""
        name = name.lower().removeprefix("www.")
        for page in self.pages:
            found = (urlsplit(page).hostname or "").removeprefix("www.")
            if found == name or found.endswith(f".{name}"):
                return True
        self.dropped.append(Dropped(kind="site", value=name))
        return False

    def quote(self, words: str, *texts: str) -> str | None:
        """These words as they stand in the first of these texts that has them, or None."""
        for text in texts:
            if found := find_quote(words, text):
                return found
        self.dropped.append(Dropped(kind="quote", value=words))
        return None
