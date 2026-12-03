"""Picks a job's product, team and priority from the sheet's dropdowns, if somebody said them in the meeting.

Claude only points: to one of the dropdown's values, and to the words that say so. A value that isn't in the dropdown,
or words that aren't in the job's lines, leave the cell blank.
"""

from dataclasses import dataclass

from pydantic import BaseModel

from ..claude import Checker, Claude, prompt
from ..notes.words import as_json
from .sheet import Lists

JOB = "tracker"
VERSION = 1


class Choice(BaseModel):
    """What the cells should say. Empty if nobody said it."""

    product: str = ""
    team: str = ""
    priority: str = ""


class _Said(BaseModel):
    words: str
    value: str


class _Reply(BaseModel):
    product: _Said | None
    team: _Said | None
    priority: _Said | None


@dataclass(frozen=True)
class Given:
    """A job as it was given: its text, and who said what."""

    text: str
    lines: tuple[tuple[str | None, str], ...]

    def for_claude(self, lists: Lists) -> str:
        return as_json(
            {
                "job": self.text,
                "lines": [{"who": who, "text": text} for who, text in self.lines],
                "lists": lists.model_dump(include={"product", "team", "priority"}),
            }
        )


async def choose(claude: Claude, given: Given, lists: Lists) -> Choice:
    """Raises `ClaudeError` if Claude can't be asked."""

    def check(reply: _Reply, checker: Checker) -> Choice:
        def said(one: _Said | None, among: tuple[str, ...]) -> str:
            if one is None or not checker.known(one.value, among):
                return ""
            return one.value if checker.quote(one.words, *(text for _, text in given.lines)) else ""

        return Choice(
            product=said(reply.product, lists.product),
            team=said(reply.team, lists.team),
            priority=said(reply.priority, lists.priority),
        )

    return (await claude.ask(JOB, prompt(JOB, VERSION), given.for_claude(lists), reply=_Reply, check=check)).value
