"""What's left of the talk when the words that are for the agent are taken out. The raised hand reads only that.

It follows the same lines and the same clock as the agent, so each word is read by exactly one of them. A line can have
both: after "Haan, final." may come the agent's name and an order, and the first half still settles something.
"""

from ..contracts.base import Ms
from ..contracts.events import Line
from .calls import Calls, called_settings


class Rest:
    def __init__(self) -> None:
        self._calls = Calls(called_settings())
        self._left: dict[str, str] = {}
        """The words that aren't for the agent, of the lines that have some which are."""

    def reach(self, at: Ms) -> None:
        self._calls.reach(at)

    def press(self, at: Ms) -> None:
        self._calls.press(at)

    def hear(self, line: Line) -> bool:
        """Whether the whole line is for the agent."""
        if self._calls.knows(line):
            return self._left.get(line.id) == ""
        self._calls.reach(line.start)
        rest = self._calls.hear(line).rest
        if line.settled and rest != line.text:
            self._left[line.id] = rest
        return line.settled and not rest

    def of(self, line: Line) -> Line:
        """The line without what's for the agent."""
        return line.model_copy(update={"text": self._left[line.id]}) if line.id in self._left else line
