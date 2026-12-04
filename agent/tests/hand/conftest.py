"""A meeting with the real hub, the raised hand and the agent that's called, where the test says what Claude replies."""

import asyncio
import json
import os
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import httpx2
import pytest

from buildberry.brand import brand
from buildberry.bus import Bus
from buildberry.called import agent as called
from buildberry.called.calls import called_settings
from buildberry.called.dialogue import record_of
from buildberry.claude import client, prompt
from buildberry.claude.pretend import Reply, Server
from buildberry.contracts.base import Pattern
from buildberry.contracts.decision import DecisionRecord
from buildberry.contracts.events import (
    AgentChanged,
    Answer,
    Hand,
    HandDown,
    HandUp,
    Heard,
    Line,
    Meeting,
    Snapshot,
)
from buildberry.contracts.inside import RecordWritten, SoundReached
from buildberry.hand import watch
from buildberry.hand.look import JOB, VERSION
from buildberry.hand.saved import SavedHand, saved_hands
from buildberry.hand.watch import HandSettings, Watch
from buildberry.hearing.dialogue import dialogue
from buildberry.hub.engine import Engine, HubSettings
from buildberry.hub.state import State
from buildberry.hub.store import Store
from buildberry.notes.dialogue import BEGAN_AT
from buildberry.settings import load

HUB = HubSettings(port=8790, pages="", last_words_seconds=0.05, busy_load=1000, busy_memory_mb=0)
TIMES = load("hand", HandSettings).model_copy(
    update={"batch_seconds": 5.0, "turns": 2, "wait_seconds": 7.0, "notice_seconds": 10.0}
)
"""The tests count on these. The made-up meetings are played with the real ones."""
POSTGRES = "decision-sessions-in-postgres"
PLAN = "Sessions ko Redis mein daal dete hain."
SENTENCE = "Redis humne mana kiya tha, kyunki ek server kam chalana tha."


class TwoJobs(Server):
    """Replies to the judge and to the second look, each in turn and the last one from then on."""

    def __init__(self) -> None:
        super().__init__()
        self.judge: list[Any] = [{"against": []}]
        self.look: list[Any] = [stands()]
        self.agent: list[Any] = [{"against": []}]
        """For what somebody asks the agent. This is no answer, so a test publishes its own."""
        self.look_goes_on = asyncio.Event()
        self.look_goes_on.set()
        self.looked: list[dict[str, Any]] = []
        self.judged: list[dict[str, Any]] = []

    async def _handle(self, request: httpx2.Request) -> httpx2.Response:
        asked = json.loads(request.content)
        looks = asked["system"][0]["text"] == prompt(JOB, VERSION).text
        data = json.loads(asked["messages"][0]["content"][-1]["text"])
        if looks or "said" in data:  # the rest is what somebody asked the agent
            (self.looked if looks else self.judged).append(data)
        replies = self.look if looks else self.judge if "said" in data else self.agent
        if looks:
            await self.look_goes_on.wait()
        reply = replies.pop(0) if len(replies) > 1 else replies[0]
        self.replies = [Reply((json.dumps(reply),)) if isinstance(reply, dict) else reply]
        return await super()._handle(request)


def stands(record_words: str = "Redis", said_words: str = "Redis mein daal dete hain", **more: str) -> dict[str, str]:
    """What the second look replies when the hand should go up."""
    return {
        "why": "They plan it.",
        "now": "stands",
        "record_words": record_words,
        "said_words": said_words,
        "sentence": SENTENCE,
    } | more


def now(answer: str) -> dict[str, str]:
    return {"why": "So it is.", "now": answer, "record_words": "", "said_words": "", "sentence": ""}


def against(
    said_words: str = "Redis mein daal dete hain", decision: str = POSTGRES, sure: bool = True
) -> dict[str, Any]:
    """What the judge replies to talk that goes against a decision."""
    conflict = {"decision": decision, "decision_words": "Redis", "said_words": said_words, "reason": "It's Redis."}
    return {"against": [conflict | {"sure": sure}]}


def sessions_record(**shared: Any) -> DecisionRecord:
    """The decision about sessions, from an earlier meeting."""
    card = next(card for card in dialogue("corrected").answers.cards if card.name == "sessions-in-postgres")
    record = record_of(card, "corrected")
    return record.model_copy(
        update={"shared": record.shared.model_copy(update={"meeting_id": "meeting-earlier"} | shared)}
    )


class Room:
    """One run of the program, with a meeting that's on."""

    def __init__(self, data: Path) -> None:
        self.server = TwoJobs()
        self.bus = Bus()
        self.store = Store(data)
        self.folder = data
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
                self.store.save_record(sessions_record())
        self.everything = self.bus.subscribe(HandUp, HandDown)
        self._to_watch = self.bus.subscribe(*watch.TAKEN)
        self._to_agent = self.bus.subscribe(*called.TAKEN)
        self.engine = Engine(self.bus, self.store, HUB)
        claude = self.server.claude()
        self.watch = Watch(self.bus, claude, self.store, TIMES, data)
        self.agent = called.Agent(self.bus, claude, self.store, called_settings())
        running = (self.engine.run(), self._watch(), self._listen(), self.agent.run())
        self._running = [asyncio.create_task(one) for one in running]

    async def _watch(self) -> None:
        async for message in self._to_watch:
            self.watch.take(message)

    async def _listen(self) -> None:
        async for message in self._to_agent:
            self.agent.take(message)

    async def stop(self) -> None:
        self.watch.close()
        for task in self._running:
            task.cancel()
        await asyncio.gather(*self._running, return_exceptions=True)
        self.store.close()

    async def publish(self, *messages: Pattern) -> None:
        for message in messages:
            self.bus.publish(message)
        while True:
            for _ in range(60):
                await asyncio.sleep(0)
            if not self.watch.busy and not self.agent.busy:
                return
            await self.watch.settle()
            await self.agent.settle()

    async def hear(self, text: str, at: int, speaker: str = "speaker-1", settled: bool = True) -> None:
        """A line of talk that begins at this second and takes two, and everything that comes of it."""
        text = text.replace("{agent}", brand().agent.name)
        line = Line(id=f"line-{at}", speaker=speaker, text=text, start=at * 1000, end=at * 1000 + 2000, settled=settled)
        await self.publish(SoundReached(at=at * 1000), Heard(at=line.end, line=line))

    async def _until(self, true: Callable[[], bool]) -> None:
        for _ in range(2000):
            if true():
                return
            await asyncio.sleep(0.001)
        raise TimeoutError

    async def hear_during_a_look(self, text: str, at: int, speaker: str = "speaker-1") -> None:
        """A line that the judge has read before the second look is over."""
        line = Line(id=f"line-{at}", speaker=speaker, text=text, start=at * 1000, end=at * 1000 + 2000, settled=True)
        judged = len(self.server.judged)
        self.server.look_goes_on.clear()
        self.bus.publish(SoundReached(at=line.start))
        await self._until(lambda: len(self.server.looked) == 1)
        self.bus.publish(Heard(at=line.end, line=line))
        await self._until(lambda: len(self.server.judged) > judged and not self.watch.judging)
        self.server.look_goes_on.set()
        await self.publish()

    async def silence(self, *until: int) -> None:
        for at in until:
            await self.publish(SoundReached(at=at * 1000))

    async def write(self, record: DecisionRecord) -> None:
        await self.publish(RecordWritten(record=record))

    async def plan_against_it(self, at: int = 10) -> None:
        """They agree on Redis, and the talk moves on."""
        self.server.judge = [against(), {"against": []}]
        await self.hear(PLAN, at)
        await self.hear("Theek hai, kar dunga.", at + 3, "speaker-2")

    async def raise_hand(self, at: int = 10) -> Hand:
        await self.plan_against_it(at)
        await self.hear("Aur deployment?", at + 6)
        await self.silence(at + 10, at + 13)
        assert self.hand is not None
        return self.hand

    @property
    def shown(self) -> Snapshot:
        return self.engine.snapshot()

    @property
    def hand(self) -> Hand | None:
        return self.shown.hand

    @property
    def answers(self) -> tuple[Answer, ...]:
        return self.shown.answers

    @property
    def saved(self) -> list[SavedHand]:
        return [*saved_hands(self.folder, "meeting-login").values()]

    async def published[M: Pattern](self, kind: type[M]) -> list[M]:
        """Every hand that went up or down since the last time."""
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
    await room.publish(AgentChanged(at=0, state="listening"))
    return room
