"""Follows the lines of a meeting and finds what's said to the agent, also when it takes more than one line.

A speech service begins a new line at every pause. So the name can stand alone, with the question in the line after it
or in the one before, and an order can go on after a pause. It's always the same person who goes on. Only its name alone
can seem to be somebody else's, because a service often mistakes the voice of a single word.

It decides from the lines and their times alone. `called` carries out what it finds, and the notes ask one of their own
which words to leave to it, so both always come to the same result.
"""

from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Literal

from pydantic import Field

from ..contracts.base import Ms
from ..contracts.events import Line
from ..settings import Settings, load
from .name import Kind, Name, Said, agents_name, in_sentences, shape, split, tells_to_stop

type How = Literal["name", "button", "follow_up", "typed"]


class CalledSettings(Settings):
    misheard: tuple[str, ...]
    follow_up_seconds: float = Field(ge=0)
    question_seconds: float = Field(ge=0)
    pause_seconds: float = Field(ge=0)
    stop_seconds: float = Field(ge=0)
    lines_before: int = Field(ge=0)
    lines_of_meeting: int = Field(ge=0)
    meetings_before: int = Field(ge=0)
    looked_up_minutes: float = Field(ge=0)


def called_settings() -> CalledSettings:
    return load("called", CalledSettings)


@dataclass(frozen=True)
class Call:
    """Something that's said or typed to the agent."""

    kind: Kind
    words: str
    """Without its name."""
    how: How
    lines: tuple[Line, ...] = ()
    """The lines it's in. None when it was typed."""

    @property
    def speaker(self) -> str | None:
        return max(self.lines, key=lambda line: len(line.text)).speaker if self.lines else None


@dataclass(frozen=True)
class _Answered:
    """An answer that's over, so people can go on without the name."""

    speaker: str
    at: Ms
    asked_back: bool


@dataclass(frozen=True)
class Heard:
    """What one line means to the agent."""

    call: Call | None
    """What it can act on now."""
    rest: str
    """The words of the line that aren't for it."""


class Calls:
    """The calls of one meeting.

    It has to be handed the clock, and every line each time it's heard, in the order they come. Before `hear` comes
    `reach` with the line's start.
    """

    def __init__(self, settings: CalledSettings, name: Name | None = None) -> None:
        self._settings = settings
        self._name = name or agents_name(settings.misheard)
        self._seen: set[str] = set()
        self._last: Line | None = None
        self._growing: Line | None = None
        """The newest line that may still change."""
        self._open: Call | None = None
        """Its name alone, or something that was begun."""
        self._pressed: Ms | None = None
        self._answered: _Answered | None = None

    def skip(self, lines: Iterable[str]) -> None:
        """These lines were heard before the program was stopped."""
        self._seen.update(lines)

    def knows(self, line: Line) -> bool:
        """Whether this line was settled before."""
        return line.id in self._seen

    @property
    def begun(self) -> Call | None:
        """Its name alone, or something to it that may still go on."""
        return self._open

    def press(self, at: Ms) -> None:
        """Somebody pressed Ask, so the next line is for the agent."""
        self._pressed = at

    def answered(self, speaker: str | None, at: Ms, asked_back: bool = False) -> None:
        """An answer to this person is over, so they can ask again without the name.

        If the answer `asked_back`, anybody can reply to it, also with what isn't a question.
        """
        self._answered = _Answered(speaker, at, asked_back) if speaker else None

    def stop(self) -> None:
        """Somebody told the agent to stop, so nothing more is for it until it's called again."""
        self._open = self._pressed = self._answered = None

    def leave_the_line(self) -> None:
        """What's being said right now isn't for the agent either."""
        if self._growing:
            self._seen.add(self._growing.id)

    def may_go_on(self, at: Ms) -> bool:
        """Whether something can still be said to the agent without calling it again."""
        if self._open:
            return True
        until = -1.0
        if self._pressed is not None:
            until = self._pressed + self._settings.question_seconds * 1000
        if self._answered:
            until = max(until, self._answered.at + self._settings.follow_up_seconds * 1000)
        growing = self._growing
        return at <= until or (growing is not None and growing.id not in self._seen and growing.start <= until)

    def grows(self, line: str | None) -> bool:
        """Whether this is the newest line and may still change."""
        return self._growing is not None and self._growing.id == line and line not in self._seen

    def question_before(self, line: Line) -> Call | None:
        """What a line asks that is only the name, also if it may still change: what was said just before it."""
        said, before = self._name.said(line.text), self._last
        if line.id in self._seen or before is None or said is None or said.kind != "bare" or said.rest:
            return None
        if line.start > before.end + self._settings.pause_seconds * 1000:
            return None
        *_, words = in_sentences(before.text)
        asked = shape(words)
        return Call(asked, words, "name", (before, line)) if asked else None

    def reach(self, at: Ms) -> Call | None:
        """What was begun and that nobody went on with."""
        begun = self._open
        if begun is None:
            return None
        until = begun.lines[-1].end + self._patience(begun)
        growing = self._growing
        if growing and growing.id not in self._seen and growing.start <= until:
            until = max(until, growing.end + self._patience(begun))  # it may be what goes on
        if at <= until:
            return None
        self._open = None
        return None if begun.kind == "bare" else begun

    def hear(self, line: Line) -> Heard:
        """What a line means, once it's settled. One that comes again, such as with its voice's name, is nothing new."""
        if not line.settled:
            self._growing = line
        if not line.settled or line.id in self._seen:
            return Heard(None, line.text)
        said, asked = self._name.said(line.text), self.question_before(line)
        self._seen.add(line.id)
        # What was said to it already isn't asked once more when its name comes again.
        self._last = None if said else line
        pressed, begun = self._pressed, self._open
        if said is None and pressed is not None and line.start >= pressed:
            self._pressed = None
            if line.start <= pressed + self._settings.question_seconds * 1000:
                return self._found(Said(*self._all_of(line.text)), line, "button")
        if said is None and begun is not None and self._goes_on(begun, line):
            self._open = None
            if begun.kind == "bare" and tells_to_stop(line.text):
                return Heard(Call("stop", line.text, begun.how, (*begun.lines, line)), "")
            kind, words, rest = self._all_of(f"{begun.words} {line.text}")
            return Heard(Call(kind, words, begun.how, (*begun.lines, line)), rest)
        if said is None:
            if self._follows_the_answer(line):
                return Heard(Call(shape(line.text) or "unfinished", line.text, "follow_up", (line,)), line.text)
            return Heard(None, line.text)
        self._pressed = None
        if asked:
            self._open = None
            return Heard(asked, "")
        return self._found(said, line, "name")

    def _found(self, said: Said, line: Line, how: How) -> Heard:
        call = Call(said.kind, said.words, how, (line,))
        if said.kind == "hello":  # it's greeted back, and can be asked something as after its name alone
            self._open = replace(call, kind="bare", words="")
            return Heard(call, said.rest)
        self._open = call if said.kind in ("bare", "unfinished") else None
        return Heard(None if self._open else call, said.rest)

    def _all_of(self, text: str) -> tuple[Kind, str, str]:
        kind, words, rest = split(in_sentences(text))
        return kind, words, " ".join(rest)

    def _goes_on(self, begun: Call, line: Line) -> bool:
        after = line.start - begun.lines[-1].end
        # After its name alone, people may also have gone on talking to each other.
        ends = split(in_sentences(line.text))[0] == "end"
        for_it = ends or shape(line.text) is not None or tells_to_stop(line.text)
        if line.speaker != begun.speaker:
            return begun.kind == "bare" and after <= self._settings.pause_seconds * 1000 and for_it
        return after <= self._patience(begun) and (begun.kind != "bare" or for_it)

    def _patience(self, begun: Call) -> float:
        settings = self._settings
        return 1000 * (settings.question_seconds if begun.kind == "bare" else settings.pause_seconds)

    def _follows_the_answer(self, line: Line) -> bool:
        """Whether this may go on with what the agent said last. Claude has the last word on it."""
        last = self._answered
        if last is None or line.start > last.at + self._settings.follow_up_seconds * 1000:
            return False
        if last.asked_back:
            return line.end >= last.at  # people reply before the question is quite over
        return line.speaker == last.speaker and line.start >= last.at and shape(line.text) == "question"
