"""Takes the agent's own words out of what the microphone hears.

The browser removes the agent's voice from the microphone. When the server or the laptop stutters, a second or more of
it can still come through. Then a speech service writes it down as if somebody had said it, usually with a few words
misheard. Such words are found again in what the agent was saying at that moment, and taken out before anybody else
reads the line. So it can't call itself, answer itself or put its words on the board as somebody else's.

What people say meanwhile stays, also in the same line, because that's how they stop it. Only one or two words over its
voice are lost, such as "theek hai", unless they're its name, a word that stops it or a question. What was heard of a
line before it spoke is people's, and only the words after that are looked at.
"""

import math
import re
from collections.abc import AsyncGenerator, AsyncIterator, Iterable
from dataclasses import dataclass, field
from weakref import WeakKeyDictionary

from rapidfuzz import fuzz

from ..brand import brand
from ..bus import Bus
from ..called.calls import called_settings
from ..called.name import shape
from ..contracts.events import Line
from ..hearing.base import Hearing
from ..sound.clock import Piece

AFTER_MS = 400
"""How long its last word can stay in the room and on its way."""
SCRAP = 2
"""A line with no more words than this, heard while it speaks, is a scrap of its voice, however it was misheard."""
SCRAP_AFTER_MS = 2000
"""For this long after it spoke, such a short line is still its own if all the words are."""
KEPT_LINES = 5
"""More lines than this aren't open at once."""
KEPT_MS = 120_000
"""A line can be heard once more this long after it began."""
ALIKE = 70
"""From 0 to 100. Two words that are at least this alike can be the same one, misheard."""
IN_A_ROW = 3
"""So many words of its own after each other are its own, also in a line with other words."""
MOST = 0.6
"""If this much of a line is its own, the rest is too, only misheard."""
CUT_OFF = 3
"""So many letters of a word are enough to know it by, if it's the last one."""
LEFT_OUT = 2
"""So many of its words may be missing from what was heard."""

_WORD = re.compile(r"\w+(?:['’]\w+)?")


@dataclass
class Stretch:
    """One time that it speaks. The times are the meeting's."""

    own: "OwnWords"
    began: int
    ended: float = math.inf
    words: list[str] = field(default_factory=list)

    def say(self, text: str) -> None:
        """It says this next."""
        self.words += _words(text)

    def end(self) -> None:
        """It's silent."""
        self.ended = min(self.ended, self.own.now)


class OwnWords:
    """What the agent has said lately, and when."""

    def __init__(self, stops: Iterable[str] = ()) -> None:
        """`stops` are the words that make it stop. A short line with one is always a person's. So is a longer one,
        if it isn't saying the word itself."""
        self._stops = frozenset(word.lower() for word in stops)
        self.now = 0
        """How far the microphone's sound has come."""
        self._said: list[Stretch] = []
        self._peoples: dict[str, int] = {}
        """How many words of a line were heard before it spoke."""

    def begin(self) -> Stretch:
        """From now on the microphone may hear it."""
        self._said = [one for one in self._said if one.ended > self.now - KEPT_MS]
        self._said.append(Stretch(self, self.now))
        self._peoples = {line: words for line, words in list(self._peoples.items())[-KEPT_LINES:]}
        return self._said[-1]

    def without(self, line: Line) -> Line:
        """The line as people said it. It has no text if all of it was the agent."""
        found = list(_WORD.finditer(line.text))
        meanwhile = self._around(line, AFTER_MS)
        if not meanwhile:
            self._peoples[line.id] = len(found)
        peoples = self._peoples.get(line.id, 0)
        if not meanwhile or not peoples or line.start >= meanwhile[0].began:
            return self._judge(line)
        if len(found) <= peoples:
            return line
        first = found[peoples].start()
        rest = line.model_copy(update={"text": line.text[first:]})
        left = self._judge(rest).text
        return line if left == rest.text else line.model_copy(update={"text": (line.text[:first] + left).strip()})

    def _judge(self, line: Line) -> Line:
        found = list(_WORD.finditer(line.text))
        heard = [word[0].lower() for word in found]
        meanwhile = self._words_around(line, AFTER_MS)
        if len(heard) <= SCRAP:
            if self._stops.intersection(heard):
                return line
            if self._is_scrap(line, heard, meanwhile):
                return _nobodys(line)
        if not meanwhile or not found:
            return line
        mine = _find(heard, meanwhile)
        told = any(word in self._stops and not its for word, its in zip(heard, mine, strict=True))
        if sum(mine) >= MOST * len(mine) and not told:
            return _nobodys(line)
        text = line.text
        for first, last in reversed(_rows(mine)):
            if last - first >= IN_A_ROW:
                end = found[last].start() if last < len(found) else len(text)
                text = text[: found[first].start()] + text[end:]
        return line if text == line.text else line.model_copy(update={"text": text.strip()})

    def _is_scrap(self, line: Line, heard: list[str], meanwhile: list[str]) -> bool:
        """Whether so short a line is its own voice. A short question isn't, unless it's saying that itself."""
        around = self._words_around(line, SCRAP_AFTER_MS)
        if not heard or not around:
            return False
        if all(any(_alike(word, its) for its in around) for word in heard):
            return True
        return bool(meanwhile) and shape(line.text) is None

    def _words_around(self, line: Line, after: int) -> list[str]:
        """What it was saying during this line, or until so many milliseconds before it."""
        return [word for one in self._around(line, after) for word in one.words]

    def _around(self, line: Line, after: int) -> list[Stretch]:
        return [one for one in self._said if line.start <= one.ended + after and line.end >= one.began]


def _nobodys(line: Line) -> Line:
    return line.model_copy(update={"text": "", "speaker": None})


def _words(text: str) -> list[str]:
    return [word.lower() for word in _WORD.findall(text)]


def _find(heard: list[str], own: list[str]) -> list[bool]:
    """Which of the words that were heard are its own: the most that come close together and in the same order."""
    same = [[_alike(one, other) for other in own] for one in heard]
    if len(heard[-1]) >= CUT_OFF:  # it may have been stopped in the middle of its last word
        same[-1] = [alike or other.startswith(heard[-1]) for alike, other in zip(same[-1], own, strict=True)]
    size = len(heard) + LEFT_OUT
    return max((_in_order(same, start, start + size) for start in range(max(len(own) - size, 0) + 1)), key=sum)


def _alike(one: str, other: str) -> bool:
    """Whether these can be the same word, misheard. Short words are too much like each other for that."""
    if min(len(one), len(other)) <= 3 or abs(len(one) - len(other)) > 2:
        return one == other
    return fuzz.ratio(one, other) >= ALIKE


def _in_order(same: list[list[bool]], start: int, stop: int) -> list[bool]:
    """The longest way to match what was heard with these words of its own."""
    stop = min(stop, len(same[0]))
    best = [[0] * (stop + 1) for _ in range(len(same) + 1)]
    for row in reversed(range(len(same))):
        for column in reversed(range(start, stop)):
            skip = max(best[row + 1][column], best[row][column + 1])
            best[row][column] = max(skip, best[row + 1][column + 1] + 1 if same[row][column] else 0)
    mine = [False] * len(same)
    row, column = 0, start
    while row < len(same) and column < stop:
        if same[row][column] and best[row][column] == best[row + 1][column + 1] + 1:
            mine[row] = True
            row, column = row + 1, column + 1
        elif best[row + 1][column] >= best[row][column + 1]:
            row += 1
        else:
            column += 1
    return mine


def _rows(mine: list[bool]) -> list[tuple[int, int]]:
    """The first word of each row of its own words, and the word after the last."""
    rows: list[tuple[int, int]] = []
    for place, is_mine in enumerate(mine):
        if is_mine and rows and rows[-1][1] == place:
            rows[-1] = (rows[-1][0], place + 1)
        elif is_mine:
            rows.append((place, place + 1))
    return rows


class WithoutOwnWords:
    """A hearing that leaves out what the agent says."""

    def __init__(self, hearing: Hearing, own: OwnWords) -> None:
        self._hearing = hearing
        self._own = own
        self.fastest = hearing.fastest

    async def hear(self, pieces: AsyncIterator[Piece]) -> AsyncGenerator[Line]:
        async def passing() -> AsyncIterator[Piece]:
            async for piece in pieces:
                self._own.now = piece.end
                yield piece

        async for line in self._hearing.hear(passing()):
            yield self._own.without(line)


_OWN: WeakKeyDictionary[Bus, OwnWords] = WeakKeyDictionary()


def own_words(bus: Bus) -> OwnWords:
    """The agent's own words in the program that has this bus."""
    if bus not in _OWN:
        _OWN[bus] = OwnWords((brand().agent.name, *called_settings().misheard, "ruko", "ruk", "stop"))
    return _OWN[bus]
