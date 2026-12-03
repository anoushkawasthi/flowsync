"""Reads an answer while Claude writes it.

Its first line says what it rests on. It's checked before anything else is given out, so nothing that was spoken has to
be taken back. Then come the words, in pieces that end where a voice would pause.
"""

import re
from collections.abc import Container, Iterable
from dataclasses import dataclass
from typing import Literal

from ..hearing.letters import HINDI, EnglishLetters

MOST_SENTENCES = 2
MOST_IN_A_SUMMARY = 4
NOT_DECIDED = "Iska koi record nahi mila, abhi decide nahi hua."
"""Said in place of an answer that rests on records that don't exist."""

_PIECE = re.compile(r".*?[,.;:!?…](?=\s)", re.S)
_MARKS = re.compile(r"(?<!\w)[*_`#]{1,3}(?=\S)|(?<=\S)[*_`]{1,3}(?!\w)|^\s*[-•]\s+")
"""Signs that make text bold and the like. The one in `user_id` isn't such a sign."""

type For = Literal["answer", "order", "not_for_me", "look_up"]
type Language = Literal["Hindi-English", "English"]
type Where = Literal["look up", "progress", "jobs"]

_LOOK_UP = re.compile(r"(look up|progress|jobs) in (Hindi-English|English): ?(\S.*)")
_RESTS_ON = re.compile(r"(records|summary): ?(?:none|decision-[a-z0-9-]+(?:, ?decision-[a-z0-9-]+)*)")


@dataclass(frozen=True)
class ToLookUp:
    """What the answer needs first."""

    where: Where
    """On the web, in the project, or among everybody's jobs."""
    what: str
    """The question for the web, the days of progress to look back, or whose jobs."""
    language: Language
    """What to answer in."""


def spoken(text: str, words: Iterable[str] = ()) -> str:
    """The text as a voice can say it: without signs and Hindi script, and with the project's words spelled right."""
    text = re.sub(r"\s+", " ", _MARKS.sub("", text)).strip().strip('{}[]"').strip()
    return EnglishLetters(words)(text) if re.search(f"[{HINDI}]", text) else text


def first_sentences(text: str, most: int) -> str:
    return " ".join(re.split(r"(?<=[.!?…])\s+", text.strip())[:most])


class Reply:
    """One reply. `pieces` takes what has come in of it, and gives what can be spoken now."""

    def __init__(self, records: Container[str], words: tuple[str, ...] = ()) -> None:
        """`words` are names of the project, spelled as they should be shown."""
        self._known = records
        self._words = words
        self._first = ""
        self._waiting = ""
        self._sentences = 0
        self._most = MOST_SENTENCES
        self.kind: For | None = None
        """Known once the first line has been read."""
        self.named: tuple[str, ...] = ()
        """Every record that the first line names, whether it exists or not."""
        self.look_up: ToLookUp | None = None
        self.text = ""
        """All that was given out so far."""

    @property
    def records(self) -> tuple[str, ...]:
        return tuple(name for name in self.named if name in self._known)

    def pieces(self, text: str) -> list[str]:
        if self.kind is None:
            self._first += text
            first, newline, text = self._first.lstrip().partition("\n")
            if not newline:
                return []
            self._begin(first)
        if self.kind != "answer":
            return []
        self._waiting += text
        found = []
        while piece := _PIECE.match(self._waiting):
            self._waiting = self._waiting[piece.end() :]
            found += self._give(piece[0])
        return found

    def rest(self) -> list[str]:
        """What's left when the whole reply has come in. Raises `ValueError` if it can't be used."""
        if self.kind is None:
            self._begin(self._first.strip())
        if self.kind != "answer":
            return []
        last, self._waiting = self._waiting, ""
        found = self._give(last)
        if not self.text:
            raise ValueError("there's no answer after the first line")
        return found

    def _begin(self, first: str) -> None:
        first = first.strip().strip("`").strip()
        if first in ("order", "not for me"):
            self.kind = "order" if first == "order" else "not_for_me"
            return
        if asks := _LOOK_UP.fullmatch(first):
            self.kind = "look_up"
            where: Where = "progress" if asks[1] == "progress" else "jobs" if asks[1] == "jobs" else "look up"
            self.look_up = ToLookUp(where, asks[3], "English" if asks[2] == "English" else "Hindi-English")
            return
        rests_on = _RESTS_ON.fullmatch(first)
        if rests_on is None:
            raise ValueError(f"the first line says neither what it rests on nor anything else it may: {first[:80]}")
        self.kind = "answer"
        if rests_on[1] == "summary":
            self._most = MOST_IN_A_SUMMARY
        self.named = tuple(dict.fromkeys(re.findall(r"decision-[a-z0-9-]+", first)))

    def _give(self, piece: str) -> list[str]:
        if self.named and not self.records:
            piece = "" if self.text else NOT_DECIDED
            self._sentences = self._most - 1
        piece = spoken(piece, self._words)
        if not piece or self._sentences >= self._most:
            return []
        if re.search(r"[.!?…]$", piece):
            self._sentences += 1
        piece = f" {piece}" if self.text else piece
        self.text += piece
        return [piece]
