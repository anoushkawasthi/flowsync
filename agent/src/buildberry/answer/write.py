"""Asks Claude for an answer, and hands on its words while they come in."""

import logging
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from ..claude import Checker, Claude, ClaudeError, prompt
from ..contracts.decision import DecisionRecord
from ..contracts.events import Line
from ..hub.state import State
from ..notes.words import as_json, speaker_of
from ..settings import SettingsError
from .look_up import LookedUp, look_up
from .material import answered, board, records_today, talk, team_for_answers
from .project import Lookups, look_at_the_project
from .reply import For, Reply

log = logging.getLogger(__name__)

JOB = "answer"
VERSION = 6
NO_ANSWER = "Abhi jawab nahi mil paya. Thodi der mein phir se poochho."
"""Said when Claude can't be reached or its reply can't be used."""

_WHOLE_MEETING = re.compile(
    r"\b(?:summ?ar\w*|recap|catch (?:me|us) up|miss(?:ed)?|so far|ab tak|abhi tak|overall|status|"
    r"(?:aaj|abhi|meeting|yahan)\b.*\b(?:kya|what)|(?:kya|what)\b.*\b(?:aaj|abhi|meeting|yahan|today)|"
    r"(?:kya|what)(?:[ -]kya)? (?:hua|happened|discuss\w*|baat\w*|chal)|(?:abhi|late|just) (?:aay[aie]|join\w*|came)|"
    r"what did (?:we|you|i)|who (?:does|is doing)|kaun kya)\b",
    re.I,
)
"""Words that ask about more than the last lines of talk."""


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
    *,
    lines_of_meeting: int = 0,
    looked_up: LookedUp | None = None,
    lookups: Lookups | None = None,
) -> Answered:
    """Answer what was said to the agent. `say` gets each piece as soon as it's sure.

    `lines_of_meeting` is how many lines of talk go along when the question is about the whole meeting. `looked_up`
    is what was found on the web in this one, and `lookups` is where the project's progress and the jobs come from.

    There's always an answer, unless the words are an order or weren't said to the agent.
    """
    lines = max(lines_before, lines_of_meeting) if about_the_meeting(asked.words) else lines_before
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
            "records_today": records_today(state, records),
            "board": board(state),
            "talk": talk(state, lines, asked.lines),
            "answered": answered(state),
            "asked": asked_for_claude(asked, state),
        }
    )
    try:
        stable = as_json(team_for_answers(state, records))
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
    if reply.look_up:
        need = reply.look_up
        if need.where == "look up":
            before = looked_up or LookedUp(minutes=0)
            text = await look_up(claude, state, records, need.what, need.language, asked.lines, before, say)
        else:
            who = speaker_of(asked.lines[-1], state) if asked.lines else None
            text = await look_at_the_project(claude, state, records, need, asked.words, who, lookups or Lookups(), say)
        return Answered("answer", text)
    return Answered(reply.kind or "answer", reply.text, reply.records)


def about_the_meeting(words: str) -> bool:
    return _WHOLE_MEETING.search(words) is not None


def asked_for_claude(asked: Asked, state: State) -> dict[str, object]:
    who = speaker_of(asked.lines[-1], state) or asked.lines[-1].speaker if asked.lines else None
    said = [line.text for line in asked.lines]
    return {"words": asked.words, "how": asked.how, "who": who, "whole_line": " ".join(said) or None}
