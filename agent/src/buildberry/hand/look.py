"""The second look: does the reason for a hand still stand, and what would the agent say?

It only stands with words from the record and words from the talk, and both are looked up here.
"""

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel

from ..answer.material import board
from ..answer.reply import spoken
from ..claude import Checker, Claude, find_quote, prompt
from ..contracts.decision import DecisionRecord
from ..contracts.events import HandReason, Line
from ..contracts.steps import Card
from ..hub.state import State
from ..notes.words import as_json, line_for_claude

log = logging.getLogger(__name__)

JOB = "hand"
VERSION = 1

type Now = Literal["stands", "noticed", "talking", "no_reason"]


class Reply(BaseModel):
    why: str
    now: Now
    record_words: str
    said_words: str
    sentence: str


@dataclass(frozen=True)
class About:
    """What a hand would be about."""

    reason: HandReason
    said: tuple[Line, ...]
    record: DecisionRecord | None = None
    card: Card | None = None

    @property
    def texts(self) -> tuple[str, ...]:
        """The words of the record, or of the card if it has none."""
        if self.record is None:
            return (self.card.text,) if self.card else ()
        shared = self.record.shared
        rejected = [text for one in shared.rejected for text in (one.option, one.why)]
        conditions = [condition.text for condition in shared.conditions]
        return tuple(filter(None, (shared.title, shared.choice, shared.why, *rejected, *conditions)))


@dataclass(frozen=True)
class Looked:
    now: Now
    sentence: str = ""
    line: str | None = None
    """The line of talk that shows it best."""


async def look(claude: Claude, state: State, about: About, before: Sequence[Line], since: Sequence[Line]) -> Looked:
    """Look at it again. It raises what the wrapper raises when there's no usable reply."""
    words = state.meeting.words if state.meeting else ()

    def check(reply: Reply, checker: Checker) -> Looked:
        if reply.now != "stands":
            return Looked(reply.now)
        record_words = checker.quote(reply.record_words, *about.texts)
        said_words = checker.quote(reply.said_words, *(line.text for line in about.said))
        sentence = one_sentence(spoken(reply.sentence, words))
        if not (record_words and said_words and sentence):
            return Looked("no_reason")
        line = next(line.id for line in about.said if find_quote(said_words, line.text))
        return Looked("stands", sentence, line)

    data = as_json(
        {
            "reason": about.reason,
            "decision": about.record and _record(about.record, state),
            "card": about.card and {"kind": about.card.kind, "text": about.card.text},
            "before": [line_for_claude(line, state) for line in before],
            "said": [line_for_claude(line, state) for line in about.said],
            "since": [line_for_claude(line, state) for line in since],
            **({} if about.reason == "against_a_decision" else {"board": board(state)}),
        }
    )
    return (await claude.ask(JOB, prompt(JOB, VERSION), data, reply=Reply, check=check)).value


def one_sentence(text: str) -> str:
    """The first sentence. A dot inside a name, such as `Next.js`, doesn't end one."""
    return re.split(r"(?<=[.?!…])\s+", text.strip(), maxsplit=1)[0]


def _record(record: DecisionRecord, state: State) -> dict[str, Any]:
    shared = record.shared
    here = state.meeting is not None and shared.meeting_id == state.meeting.id
    return {
        "title": shared.title,
        "choice": shared.choice,
        "why": shared.why,
        "rejected": [{"option": one.option, "why": one.why} for one in shared.rejected],
        "only_while": [condition.text for condition in shared.conditions],
        "decided": "earlier in this meeting" if here else f"{shared.decided_at:%d %B %Y}",
    }
