"""The hub and this part, running in a folder of the test's own, with a meeting whose sound the test makes."""

import asyncio
import os
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from buildberry.bus import Bus
from buildberry.contracts.base import Pattern
from buildberry.contracts.decision import DecisionMoment, DecisionRecord, PrivateDecision, SharedDecision
from buildberry.contracts.events import Heard, Line, Meeting, StartMeeting
from buildberry.contracts.inside import RecordWritten, SoundReached
from buildberry.contracts.sound import MICROPHONE_BYTES, PIECE_MS
from buildberry.hub.engine import Engine, HubSettings
from buildberry.hub.store import Store
from buildberry.moments import part
from buildberry.sound.clock import Piece
from buildberry.sound.saver import Saver

HUB = HubSettings(port=8790, pages="", last_words_seconds=0.05, busy_load=1000, busy_memory_mb=0)


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in os.environ:
        if name.startswith("BUILDBERRY_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("BUILDBERRY_DATA", str(tmp_path / "data"))
    return tmp_path / "data"


class Program:
    """The hub and this part. Its days are as long as the test says."""

    def __init__(self) -> None:
        self.now = datetime.now(UTC)
        self.bus = Bus()
        self.store = Store()
        self.engine = Engine(self.bus, self.store, HUB)
        self.heard = self.bus.subscribe(Pattern)
        self._a_day_passed = asyncio.Event()
        self._running = [asyncio.create_task(part.run(self.bus, lambda: self.now, day=0.01))]
        self._running.append(asyncio.create_task(self.engine.run()))

    async def stop(self) -> None:
        for task in self._running:
            task.cancel()
        await asyncio.gather(*self._running, return_exceptions=True)
        self.store.close()

    async def publish(self, *messages: Pattern) -> None:
        for message in messages:
            self.bus.publish(message)
        for _ in range(50):
            await asyncio.sleep(0)

    async def later(self, **time: float) -> None:
        """So much later, after what's done once a day has been done."""
        self.now += timedelta(**time)
        await asyncio.sleep(0.05)

    async def start(self) -> Meeting:
        request = StartMeeting(request="start", mode="table", title="Orders", everyone_agreed=True)
        await self.publish(request)
        meeting = self.engine.snapshot().meeting
        assert meeting is not None
        return meeting

    async def say(self, number: int, start: int, end: int, text: str = "Haan") -> None:
        line = Line(id=f"line-{number}", speaker=None, text=text, start=start, end=end, settled=True)
        await self.publish(Heard(at=end, line=line))

    def save_sound(self, meeting: str, until: int, loud: int = 1) -> None:
        """Sound that's never silent, after what's already there. `loud` is what its samples are."""
        piece = loud.to_bytes(2, "little") * (MICROPHONE_BYTES // 2)
        with Saver(meeting) as saver:
            for at in range(saver.reached, until, PIECE_MS):
                saver.save(Piece(at, piece))

    async def sound(self, meeting: str, until: int) -> None:
        self.save_sound(meeting, until)
        await self.publish(SoundReached(at=until))

    def decided(self, meeting: Meeting, name: str, start: int, end: int, at: int | None = None) -> DecisionRecord:
        moment = DecisionMoment(words="Haan", speaker=None, start=start, end=end, clip=None, no_clip="being_cut")
        shared = SharedDecision(
            id=f"decision-{name}",
            title=name,
            choice=name,
            why="",
            status="final",
            decided_at=meeting.began_at + timedelta(milliseconds=end if at is None else at),
            meeting_id=meeting.id,
        )
        return DecisionRecord(shared=shared, private=PrivateDecision(moment=moment))

    async def decide(self, *args: Any, **values: Any) -> None:
        await self.publish(RecordWritten(record=self.decided(*args, **values)))

    def moment(self, name: str) -> DecisionMoment:
        moment = self.engine.records()[f"decision-{name}"].private.moment
        assert moment is not None
        return moment


type StartProgram = Callable[[], Awaitable[Program]]


@pytest.fixture
async def start_program() -> AsyncIterator[StartProgram]:
    """Starts the program, always with the same data folder. The one before has to be stopped."""
    started: list[Program] = []

    async def start() -> Program:
        started.append(Program())
        await started[-1].publish()
        return started[-1]

    yield start
    await started[-1].stop()


@pytest.fixture
async def program(start_program: StartProgram) -> Program:
    return await start_program()
