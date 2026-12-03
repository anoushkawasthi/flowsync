"""A meeting with the real hub and the real agent, where the test says what's heard and what Claude replies."""

import asyncio
import json
import os
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import pytest

from buildberry.brand import brand
from buildberry.bus import Bus
from buildberry.called.agent import TAKEN, Agent
from buildberry.called.calls import called_settings
from buildberry.called.dialogue import record_of
from buildberry.claude import Claude, client
from buildberry.claude.pretend import Reply, Server
from buildberry.contracts.base import Pattern
from buildberry.contracts.events import Answer, Heard, Line, Meeting, Snapshot, Speaker, Speakers
from buildberry.contracts.inside import RecordWritten, SoundReached, StepsProposed
from buildberry.contracts.steps import AddCard, Author, Card, Step
from buildberry.hearing.dialogue import dialogue
from buildberry.hub.engine import Engine, HubSettings
from buildberry.hub.state import State
from buildberry.hub.store import Store
from buildberry.notes.dialogue import BEGAN_AT

HUB = HubSettings(port=8790, pages="", last_words_seconds=0.05, busy_load=1000, busy_memory_mb=0)
NAME = brand().agent.name
POSTGRES = "decision-sessions-in-postgres"
ANSWER = (f"records: {POSTGRES}\n", "Ek extra server chalana padta, ", "isliye. Postgres hi hai.")
QUIET = 60
"""Turns for what was started to take its next steps."""


class Room:
    """One run of the program, with a meeting that's on."""

    name = NAME

    def __init__(self, data: Path, claude: Claude | None = None) -> None:
        self.server = Server([Reply(ANSWER)])
        self.bus = Bus()
        self.store = Store(data)
        if self.store.latest().meeting is None:
            meeting = Meeting(
                id="meeting-login",
                title="Login",
                mode="table",
                people=("Asha", "Kabir"),
                words=(),
                began_at=BEGAN_AT,
                length=None,
            )
            with self.store.in_one_piece():
                self.store.save(State(), State(meeting=meeting))
        self.everything = self.bus.subscribe(Pattern)
        self._to_agent = self.bus.subscribe(*TAKEN)
        self.engine = Engine(self.bus, self.store, HUB)
        self.agent = Agent(self.bus, claude or self.server.claude(), self.store, called_settings())
        self._running = [asyncio.create_task(one) for one in (self.engine.run(), self._listen(), self.agent.run())]
        self._lines = 0

    async def _listen(self) -> None:
        async for message in self._to_agent:
            self.agent.take(message)

    async def stop(self) -> None:
        for task in self._running:
            task.cancel()
        await asyncio.gather(*self._running, return_exceptions=True)
        self.store.close()

    async def rest(self) -> None:
        """Let everybody take what was published, without waiting for Claude.

        It returns when nobody has had anything left to read for QUIET turns of the event loop in a row.
        """
        quiet = 0
        while quiet < QUIET:
            await asyncio.sleep(0)
            readers = (self.engine._messages, self._to_agent)
            quiet = 0 if any(one._waiting.qsize() for one in readers) else quiet + 1

    async def publish(self, *messages: Pattern) -> None:
        for message in messages:
            self.bus.publish(message)
        await self.settle()

    async def settle(self) -> None:
        while True:
            await self.rest()
            if not self.agent.busy:
                return
            await self.agent.settle()

    async def begin(self) -> None:
        """Two voices with names, one record, and one idea and one job on the board."""
        voices = (Speaker(id="speaker-1", name="Asha"), Speaker(id="speaker-2", name="Kabir"))
        sessions = next(card for card in dialogue("corrected").answers.cards if card.kind == "decision")
        self.bus.publish(Speakers(at=0, speakers=voices))
        self.bus.publish(RecordWritten(record=record_of(sessions, "corrected")))
        self.bus.publish(
            StepsProposed(
                author=Author(kind="agent"),
                lines=(),
                actions=(
                    AddCard(card="card-dark", kind="idea", text="Add a dark mode"),
                    AddCard(card="card-docs", kind="job", text="Write the docs"),
                ),
            )
        )
        await self.rest()

    def line(self, text: str, at: int, speaker: str | None = "speaker-1", settled: bool = True) -> Heard:
        line = Line(id=f"line-{at}", speaker=speaker, text=text, start=at * 1000, end=at * 1000 + 900, settled=settled)
        return Heard(at=line.end, line=line)

    async def hear(self, text: str, at: int, speaker: str | None = "speaker-1") -> None:
        """A line of talk that begins at this second, and everything that comes of it."""
        await self.publish(self.line(text.replace("{agent}", NAME), at, speaker))

    async def silence(self, until: int) -> None:
        await self.publish(SoundReached(at=until * 1000))

    def replies(self, *replies: "Reply | dict[str, Any] | str") -> None:
        self.server.replies = [
            Reply((one if isinstance(one, str) else json.dumps(one),)) if not isinstance(one, Reply) else one
            for one in replies
        ]

    @staticmethod
    def order(kind: str, say: str = "Ho gaya.", **values: Any) -> dict[str, Any]:
        nothing: dict[str, Any] = dict.fromkeys(("card", "text", "card_kind", "owner", "due"))
        return {
            "meant_for": "order",
            "say": say,
            "orders": [nothing | {"kind": kind, "replaces": [], "steps": []} | values],
        }

    def asked(self, number: int = -1) -> dict[str, Any]:
        """What Claude was asked, without the part that stays the same."""
        data: dict[str, Any] = json.loads(self.server.asked[number]["messages"][0]["content"][-1]["text"])
        return data

    @property
    def shown(self) -> Snapshot:
        return self.engine.snapshot()

    @property
    def answers(self) -> tuple[Answer, ...]:
        return self.shown.answers

    @property
    def cards(self) -> dict[str, Card]:
        return {card.id: card for card in self.shown.board.cards}

    @property
    def steps(self) -> list[Step]:
        return self.store.latest().steps

    async def published[M: Pattern](self, kind: type[M]) -> list[M]:
        """Everything of this kind that was published since the last time."""
        found = []
        while not self.everything._waiting.empty():
            message = await anext(self.everything)
            if isinstance(message, kind):
                found.append(message)
        return found


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Every test has its own counter and traces, a key that isn't one, and hardly any waiting."""
    for name in os.environ:
        if name.startswith("BUILDBERRY_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("BUILDBERRY_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("BUILDBERRY_CLAUDE_KEY", "sk-made-up-key")
    monkeypatch.setenv("BUILDBERRY_CALLED_STOP_SECONDS", "0.02")
    monkeypatch.setattr(client, "FIRST_WAIT", 0.0)
    return tmp_path / "data"


type OpenRoom = Callable[[], Room]


@pytest.fixture
async def open_room(tmp_path: Path) -> AsyncIterator[OpenRoom]:
    """Starts the program, always with the same data folder."""
    opened: list[Room] = []

    def open_one() -> Room:
        opened.append(Room(tmp_path))
        return opened[-1]

    yield open_one
    for room in opened:
        await room.stop()


@pytest.fixture
async def room(open_room: OpenRoom) -> Room:
    room = open_room()
    await room.begin()
    return room
