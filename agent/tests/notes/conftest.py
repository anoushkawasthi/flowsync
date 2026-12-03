"""A meeting with the real hub and the real notes, where the test says what's heard and what Claude replies."""

import asyncio
import json
import os
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from buildberry.bus import Bus
from buildberry.claude import client
from buildberry.claude.pretend import Reply, Server
from buildberry.contracts.base import Pattern
from buildberry.contracts.decision import DecisionRecord
from buildberry.contracts.events import (
    AnswerFinal,
    EndMeeting,
    FinalChoice,
    FinalQuestion,
    Heard,
    Line,
    Meeting,
    Snapshot,
)
from buildberry.contracts.inside import SoundReached
from buildberry.contracts.steps import Card
from buildberry.hub.engine import Engine, HubSettings
from buildberry.hub.state import State
from buildberry.hub.store import Store
from buildberry.notes import follow
from buildberry.notes.dialogue import BEGAN_AT
from buildberry.notes.follow import TAKEN, Notes, NotesSettings

HUB = HubSettings(port=8790, pages="", last_words_seconds=0.05, busy_load=1000, busy_memory_mb=0)
SETTINGS = NotesSettings(batch_seconds=5, lines_before=24, most_new_lines=40, lines_around=4)
EARLIER = "meeting-earlier"
NOTHING: dict[str, Any] = {"heard": [], "decided": [], "new": [], "changes": [], "withdraw": []}
QUIET = 50
"""Turns for what was started to take its next steps."""


class Room:
    """One run of the program, with a meeting that's on."""

    # Claude's replies

    @staticmethod
    def new(text: str, kind: str = "idea", lines: tuple[str, ...] = ("line-1",), **values: Any) -> dict[str, Any]:
        """A new card in Claude's reply."""
        card = {"name": "new-1", "about": None, "stance": None, "owner": None, "due": None}
        return card | {"kind": kind, "text": text, "lines": list(lines)} | values

    @staticmethod
    def change(card: str, lines: tuple[str, ...], **values: Any) -> dict[str, Any]:
        nothing = {"kind": None, "text": None, "owner": None, "due": None, "done": None}
        return nothing | {"card": card, "lines": list(lines)} | values

    @staticmethod
    def a_record(**values: Any) -> dict[str, Any]:
        """A record in Claude's reply."""
        return {
            "title": "Reports by cron job",
            "choice": "The reports are sent by a cron job.",
            "why": [],
            "rejected": [],
            "conditions": [],
            "areas": ["reports"],
            "deciding_line": "line-1",
            "deciding_words": "cron",
        } | values

    def __init__(self, data: Path, server: Server, people: tuple[str, ...]) -> None:
        self.server = server
        self.bus = Bus()
        self.store = Store(data)
        latest = self.store.latest().meeting
        if latest is None or latest.id == EARLIER:
            meeting = Meeting(
                id="meeting-reports",
                title="Reports",
                mode="table",
                people=people,
                words=(),
                began_at=BEGAN_AT,
                length=None,
            )
            with self.store.in_one_piece():
                self.store.save(State(), State(meeting=meeting))
        self.everything = self.bus.subscribe(Pattern)
        self._to_notes = self.bus.subscribe(*TAKEN)
        self.engine = Engine(self.bus, self.store, HUB)
        self.notes = Notes(self.bus, server.claude(), self.store, SETTINGS)
        self._running = [asyncio.create_task(self.engine.run()), asyncio.create_task(self._take_notes())]

    async def _take_notes(self) -> None:
        async for message in self._to_notes:
            self.notes.take(message)

    async def stop(self) -> None:
        self.notes.close()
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
            readers = (self.engine._messages, self._to_notes)
            quiet = 0 if any(one._waiting.qsize() for one in readers) else quiet + 1

    async def publish(self, *messages: Pattern) -> None:
        for message in messages:
            self.bus.publish(message)
        while True:
            await self.rest()
            if not self.notes.busy:
                return
            await self.notes.settle()

    def line(self, number: int, text: str, speaker: str = "speaker-1", at: int | None = None) -> Heard:
        """Each line comes ten seconds after the one before, if it isn't said otherwise."""
        start = number * 10_000 if at is None else at
        line = Line(id=f"line-{number}", speaker=speaker, text=text, start=start, end=start + 2000, settled=True)
        return Heard(at=start + 2400, line=line)

    async def hear(self, number: int, text: str, reply: dict[str, Any] = NOTHING, *more: dict[str, Any]) -> None:
        """One line of talk, and what Claude replies to it and to what follows from that."""
        self.replies(reply, *more)
        await self.publish(self.line(number, text))

    def replies(self, *replies: dict[str, Any]) -> None:
        self.server.replies = [Reply((json.dumps(reply),)) for reply in replies]

    async def answer(self, choice: FinalChoice, *replies: dict[str, Any], by: str | None = "Asha") -> None:
        """A person answers the open question."""
        self.replies(*replies or (self.a_record(),))
        (question,) = self.questions
        request = AnswerFinal(request=f"answer-{question.id}", by=by, question=question.id, answer=choice)
        await self.publish(request)

    async def end(self) -> None:
        await self.publish(EndMeeting(request="end"))

    async def silence(self, until: int) -> None:
        await self.publish(SoundReached(at=until))

    @property
    def shown(self) -> Snapshot:
        return self.engine.snapshot()

    @property
    def cards(self) -> dict[str, Card]:
        return {card.id: card for card in self.shown.board.cards}

    @property
    def questions(self) -> tuple[FinalQuestion, ...]:
        return self.shown.final_questions

    @property
    def record(self) -> DecisionRecord:
        (record,) = self.engine.records().values()
        return record

    def asked(self, number: int = -1) -> dict[str, Any]:
        """What Claude was asked, without the part that stays the same."""
        data: dict[str, Any] = json.loads(self.server.asked[number]["messages"][0]["content"][-1]["text"])
        return data


class Rooms:
    """Opens the program again with the same data folder."""

    def __init__(self, data: Path) -> None:
        self._data = data
        self.opened: list[Room] = []

    def open(self, *people: str) -> Room:
        self.opened.append(Room(self._data, Server(), people or ("Asha", "Kabir")))
        return self.opened[-1]

    def earlier_meeting(self, *people: str) -> None:
        """One that these people were in, and that's over."""
        began_at = BEGAN_AT - timedelta(days=7)
        meeting = Meeting(
            id=EARLIER,
            title="Earlier",
            mode="table",
            people=people,
            words=(),
            began_at=began_at,
            length=3_600_000,
        )
        store = Store(self._data)
        with store.in_one_piece():
            store.save(State(), State(meeting=meeting))
        store.close()


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Every test has its own counter and traces, a key that isn't one, and hardly any waiting."""
    for name in os.environ:
        if name.startswith("BUILDBERRY_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("BUILDBERRY_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("BUILDBERRY_CLAUDE_KEY", "sk-made-up-key")
    monkeypatch.setattr(client, "FIRST_WAIT", 0.0)
    monkeypatch.setattr(follow, "TOGETHER", 0.0)
    return tmp_path / "data"


@pytest.fixture
async def rooms(tmp_path: Path) -> AsyncIterator[Rooms]:
    rooms = Rooms(tmp_path)
    yield rooms
    for room in rooms.opened:
        await room.stop()


@pytest.fixture
async def room(rooms: Rooms) -> Room:
    return rooms.open()
