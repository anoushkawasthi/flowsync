"""Asks Claude for an answer, and hands on its words while they come in."""

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from ..claude import Checker, Claude, ClaudeError, prompt
from ..contracts.decision import DecisionRecord
from ..contracts.events import Line
from ..hub.state import State
from ..notes.words import as_json, speaker_of
from ..settings import SettingsError
from .material import answered, board, talk, team
from .reply import For, Reply

log = logging.getLogger(__name__)

JOB = "answer"
VERSION = 2
NO_ANSWER = "Abhi jawab nahi mil paya. Thodi der mein phir se poochho."
"""Said when Claude can't be reached or its reply can't be used."""


@dataclass(frozen=True)
class Asked:
    """What the agent was asked, and where."""

    words: str
    how: str
    lines: tuple[Line, ...] = ()


@dataclass(frozen=True)
class Answered:
    kind: For
    text: str = ""
    """Exactly the pieces that were handed on."""
    records: tuple[str, ...] = ()


async def write_answer(
    claude: Claude,
    state: State,
    records: Mapping[str, DecisionRecord],
    asked: Asked,
    lines_before: int,
    say: Callable[[str], None],
) -> Answered:
    """Answer from these records. `say` gets each piece as soon as it's sure.

    There's always an answer, unless the words weren't a question to the agent.
    """
    reply = Reply(records, state.meeting.words if state.meeting else ())
    problem: ValueError | None = None
    last: list[str] = []

    def check(_: str, checker: Checker) -> None:
        for name in reply.named:
            checker.known(name, records)
        if problem is not None:
            raise problem
        last.extend(reply.rest())

    data = as_json(
        {
            "board": board(state),
            "talk": talk(state, lines_before, asked.lines),
            "answered": answered(state),
            "asked": asked_for_claude(asked, state),
        }
    )
    try:
        stable = as_json(team(state, records))
        async with claude.stream(JOB, prompt("answer", VERSION), data, stable=stable, check=check) as stream:
            async for text in stream:
                try:
                    for piece in reply.pieces(text) if problem is None else ():
                        say(piece)
                except ValueError as error:
                    problem = error  # the wrapper hears of it in `check`, and counts it
        for piece in last:
            say(piece)
    except (ClaudeError, SettingsError, ValueError) as error:
        log.warning("there's no whole answer: %s", error)
        if not reply.text:
            say(NO_ANSWER)
            return Answered("answer", NO_ANSWER)
    return Answered(reply.kind or "answer", reply.text, reply.records)


def asked_for_claude(asked: Asked, state: State) -> dict[str, object]:
    who = speaker_of(asked.lines[-1], state) or asked.lines[-1].speaker if asked.lines else None
    said = [line.text for line in asked.lines]
    return {"words": asked.words, "how": asked.how, "who": who, "whole_line": " ".join(said) or None}
