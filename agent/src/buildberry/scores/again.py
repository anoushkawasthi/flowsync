"""Plays a meeting's talk through the program as it is now, to see whether a change made it better.

The hub, the notes, the agent and its hand are the real ones, and so are the calls to Claude. They get the lines that
were saved, at the moments they were said, in a store of their own: nothing that was saved of the meeting changes. They
know only what had been decided before the meeting. The meeting waits whenever a part is at work, so this tells nothing
about how long an answer takes.

Nothing is spoken either. An answer only takes as long as it would to say it, because what's said meanwhile counts
differently. A made-up person answers each "Final?" the way the settled copy says. Nobody works on the board by hand.
"""

import asyncio
from collections.abc import Iterator
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from ..bus import Bus
from ..called import agent as called
from ..called.calls import called_settings
from ..claude import Claude, Trace, trace
from ..contracts.base import Pattern
from ..contracts.decision import DecisionRecord
from ..contracts.events import (
    AgentChanged,
    AnswerFinal,
    AnswerGiven,
    EndMeeting,
    FinalChoice,
    FinalQuestion,
    FinalQuestionAsked,
    Heard,
    NameSpeaker,
    ServiceHealth,
    StopSpeaking,
)
from ..contracts.inside import SoundReached
from ..hand import watch
from ..hand.saved import saved_hands
from ..hub.engine import Engine, HubSettings
from ..hub.state import State
from ..hub.store import Store
from ..notes import follow
from ..settings import load
from .folder import ScoresSettings
from .held import Held, held_from
from .match import closeness
from .sheet import Form

SETTLES_AFTER = 1000
"""Milliseconds from the end of a line until it's settled, about as long as it takes in a real meeting."""

SILENCE = 12_000
"""Milliseconds after the last line."""

AFTER = timedelta(minutes=2)
"""How long after a meeting its last calls to Claude may come."""

_TURNS = 60
"""How often everything else gets its turn before it's clear that nothing more comes of a message."""


class Stopped(Exception):
    """A replay that didn't get to its end. The message says why."""


class Bill:
    """What the replays of one run cost. It's given every trace."""

    def __init__(self, most_usd: float, tries: int) -> None:
        self.usd = 0.0
        self.prompts: set[str] = set()
        self._most_usd = most_usd
        self._tries = tries
        self._problem = ""

    def add(self, one: Trace) -> None:
        self.usd += one.usd
        self.prompts.add(f"{one.prompt} ({one.prompt_fingerprint[:6]}) with {one.model or one.asked_model}")
        given_up = one.outcome == "failed" and one.attempt >= self._tries
        if given_up or one.outcome in ("over_limit", "no_saved_reply"):
            self.stop(one.problem or f"A call for {one.job} got no reply.")

    def stop(self, problem: str) -> None:
        self._problem = self._problem or problem

    def look(self) -> None:
        """Stop if it got too dear, or if Claude can't be reached. What's missed then isn't the agent's fault."""
        if self._problem:
            raise Stopped(self._problem)
        if self.usd > self._most_usd:
            raise Stopped(f"It has cost ${self.usd:.2f}, and it was to stop at ${self._most_usd:.2f}.")


def estimate(held: Held, settings: ScoresSettings) -> float:
    """About what a replay costs, in dollars: as much as the meeting itself, if its calls are still in the traces."""
    began, ended = held.meeting.began_at, held.meeting.began_at + timedelta(milliseconds=held.length) + AFTER
    own = [
        one
        for one in trace.read(since=began.date() - timedelta(days=1))
        if began <= one.at <= ended and one.use != "pull_requests" and not one.offline
    ]
    if any(one.job == "notes" and one.outcome == "ok" for one in own):
        return sum(one.usd for one in own)
    return len(held.lines) * settings.usd_a_line


def decided_before(store: Store, held: Held) -> list[DecisionRecord]:
    """What the agent could know when the meeting began."""
    meeting = held.meeting
    return [
        record
        for record in store.records().values()
        if record.shared.meeting_id != meeting.id and record.shared.decided_at < meeting.began_at
    ]


async def play(
    claude: Claude, bill: Bill, held: Held, form: Form, before: list[DecisionRecord], settings: ScoresSettings
) -> Held:
    """What the agent makes of the meeting now. `claude` has to give its traces to `bill`."""
    with TemporaryDirectory(prefix="buildberry-again-") as folder:
        store = Store(Path(folder))
        try:
            with store.in_one_piece():
                store.save(State(), State(meeting=held.meeting.model_copy(update={"length": None})))
                for record in before:
                    store.save_record(record)
            hands = Path(folder) / "hands"
            hands.mkdir()
            await _Room(claude, bill, held, form, store, hands, settings).hold()
            state = store.latest()
            made = held_from(state, list(saved_hands(hands, held.meeting.id).values()), {})
            return replace(made, meeting=held.meeting)
        finally:
            store.close()


class _Room:
    """One meeting, in which one thing happens after another."""

    def __init__(
        self,
        claude: Claude,
        bill: Bill,
        held: Held,
        form: Form,
        store: Store,
        hands: Path,
        settings: ScoresSettings,
    ) -> None:
        self._bill, self._held, self._form, self._settings = bill, held, form, settings
        bus = self._bus = Bus()
        self._messages = bus.subscribe(Pattern)
        hub = load("hub", HubSettings).model_copy(update={"last_words_seconds": 0.05})
        self._engine = Engine(bus, store, hub)
        self._notes = follow.Notes(bus, claude, store, load("notes", follow.NotesSettings))
        self._watch = watch.Watch(bus, claude, store, load("hand", watch.HandSettings), hands)
        self._agent = called.Agent(bus, claude, store, called_settings())
        self._parts: tuple[tuple[Any, tuple[type[Pattern], ...]], ...] = (
            (self._notes, follow.TAKEN),
            (self._watch, watch.TAKEN),
            (self._agent, called.TAKEN),
        )
        self._running: list[asyncio.Task[None]] = []
        self._at_work = asyncio.Lock()
        self._now = 0
        self._speaks_until: int | None = None
        self._final: set[int] = set()
        """The labels that were called final already."""

    async def hold(self) -> None:
        running = self._running = [
            asyncio.create_task(one) for one in (self._engine.run(), self._agent.run(), self._hand_out())
        ]
        try:
            await self._publish(AgentChanged(at=0, state="listening"))
            named: set[str] = set()
            for at, message in self._arrives():
                self._now = at
                if self._speaks_until is not None and at >= self._speaks_until:
                    self._speaks_until = None
                    await self._publish(AgentChanged(at=None, state="listening"))
                await self._publish(message)
                voice = message.line.speaker if isinstance(message, Heard) else None
                if voice and voice not in named and (name := self._held.people.get(voice)):
                    named.add(voice)
                    await self._publish(NameSpeaker(request=f"name-{voice}", speaker=voice, name=name))
            await self._publish(EndMeeting(request="end"))
        finally:
            self._notes.close()
            self._watch.close()
            for task in running:
                task.cancel()
            await asyncio.gather(*running, return_exceptions=True)

    def _arrives(self) -> Iterator[tuple[int, Pattern]]:
        """What's published, and when. Each line is heard once while it's being said, and again when it's settled."""
        arrives: list[tuple[int, Pattern]] = []
        for line in self._held.lines:
            first, *more = line.text.split()
            if more:
                middle = (line.start + line.end) // 2
                begun = line.model_copy(update={"text": first, "end": middle, "settled": False})
                arrives.append((middle, Heard(at=middle, line=begun)))
            arrives.append((line.end + SETTLES_AFTER, Heard(at=line.end + SETTLES_AFTER, line=line)))
        last = max(line.end for line in self._held.lines) + SILENCE
        arrives += [(at, SoundReached(at=at)) for at in range(1000, last, 1000)]
        yield from sorted(arrives, key=lambda one: one[0])

    async def _publish(self, message: Pattern) -> None:
        """Publish it, and wait until nothing more comes of it."""
        self._bus.publish(message)
        quiet = 0
        while quiet < _TURNS:
            await asyncio.sleep(0)
            quiet += 1
            if self._at_work.locked():
                async with self._at_work:
                    quiet = 0
        for task in self._running:
            if task.done():
                task.result()  # a part that broke ends the replay, or all that comes after it would count as missed
        self._bill.look()

    async def _hand_out(self) -> None:
        async for message in self._messages:
            async with self._at_work:
                for _ in range(_TURNS):  # the hub is always quicker than the others
                    await asyncio.sleep(0)
                for part, kinds in self._parts:
                    if isinstance(message, kinds):
                        part.take(message)
                        for busy in (self._notes, self._watch, self._agent):
                            while busy.busy:
                                await busy.settle()
                                await asyncio.sleep(0)
                self._take(message)

    def _take(self, message: Pattern) -> None:
        match message:
            case FinalQuestionAsked(question=question):
                by = next(iter(self._held.meeting.people), None)
                answer = self._choose(question)
                request = f"final-{question.id}"
                self._bus.publish(AnswerFinal(request=request, by=by, question=question.id, answer=answer))
            case AnswerGiven(answer=answer):
                takes = round(len(answer.text.split()) * self._settings.seconds_a_word * 1000)
                self._speaks_until = self._now + takes
                self._bus.publish(AgentChanged(at=None, state="speaking"))
            case StopSpeaking() if self._speaks_until is not None:
                self._speaks_until = None
                self._bus.publish(AgentChanged(at=None, state="listening"))
            case ServiceHealth(name="claude", state="down"):
                self._bill.stop(message.note)

    def _choose(self, question: FinalQuestion) -> FinalChoice:
        """What a person would tap, by the label that's about the same lines.

        Talk about one thing often has something that's turned down before the end. So a question that comes well before
        the line in which it was decided is about something else.
        """
        number = {row.id: row.number for row in self._form.rows}
        lines = frozenset(number[name] for name in question.lines if name in number)
        about = [
            at
            for at, thing in enumerate(self._form.things)
            if thing.kind in ("final", "idea")
            and thing.lines & lines
            and max(lines) >= thing.line - self._settings.near_lines
            and at not in self._final
        ]
        if not about:
            return "not_a_decision"
        best = max(about, key=lambda at: closeness(self._form.things[at].lines, lines))
        if self._form.things[best].kind == "idea":
            return "idea"
        self._final.add(best)
        return "final"
