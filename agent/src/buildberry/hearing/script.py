"""Gives text that's known beforehand at the moments it's said, in place of a paid speech service.

It listens to nothing but the time. Like a real service it gives a line word by word, settles it a moment after its end,
and misses what was lost on the way.
"""

import math
from collections import deque
from collections.abc import AsyncGenerator, AsyncIterator, Iterable
from itertools import accumulate, pairwise

from ..contracts.events import Line
from ..sound.clock import Piece

SETTLES_AFTER = 400
"""Milliseconds between the end of a line and the moment it's settled."""


class ScriptedHearing:
    """Hears these lines. Their times are places in the sound that's played."""

    fastest = math.inf

    def __init__(self, lines: Iterable[Line]) -> None:
        self._lines = sorted(lines, key=lambda line: line.start)

    async def hear(self, pieces: AsyncIterator[Piece]) -> AsyncGenerator[Line]:
        to_come = iter(self._lines)
        coming = next(to_come, None)
        being_said: list[_BeingSaid] = []
        async for piece in pieces:
            while coming and coming.start < piece.end:
                being_said.append(_BeingSaid(coming))
                coming = next(to_come, None)
            for line in tuple(being_said):
                if line.hears(piece):
                    yield line.so_far(settled=False)
                if piece.end >= line.line.end + SETTLES_AFTER:
                    being_said.remove(line)
                    if line.words:
                        yield line.so_far(settled=True)
        for line in being_said:
            if line.words:
                yield line.so_far(settled=True)


class _BeingSaid:
    """One line while it's being said. Longer words are taken to last longer."""

    def __init__(self, line: Line) -> None:
        self.line = line
        self.words: list[str] = []
        self._start = self._end = line.start
        words = line.text.split()
        ends = [0, *accumulate(map(len, words))]
        places = [line.start + (line.end - line.start) * end // ends[-1] for end in ends] if words else []
        self._to_come = deque(zip(pairwise(places), words, strict=True))

    def hears(self, piece: Piece) -> bool:
        """Whether a word was heard in this piece. A word whose middle was lost isn't heard."""
        before = len(self.words)
        while self._to_come:
            (start, end), word = self._to_come[0]
            middle = (start + end) // 2
            if middle >= piece.end:
                break
            self._to_come.popleft()
            if middle >= piece.at:
                if not self.words:
                    self._start = start
                self._end = end
                self.words.append(word)
        return len(self.words) > before

    def so_far(self, *, settled: bool) -> Line:
        """What was heard of it, from where that begins to where it ends."""
        text = " ".join(self.words)
        return self.line.model_copy(update={"text": text, "start": self._start, "end": self._end, "settled": settled})
