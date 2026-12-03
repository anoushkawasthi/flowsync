"""The hub and this part in a folder of the test's own, with a Google Meet meeting and made-up pictures of a screen."""

import asyncio
import os
from collections.abc import AsyncIterator
from fractions import Fraction
from pathlib import Path

import av
import numpy as np
import pytest

from buildberry.bus import Bus, Subscription
from buildberry.contracts.base import Pattern
from buildberry.contracts.events import Heard, Line, Meeting, ScreenShown, ServiceHealth, StartMeeting
from buildberry.contracts.inside import SoundReached, StepsProposed
from buildberry.contracts.steps import AddCard, Author, CardChanges, CardKind, ChangeCard
from buildberry.hub.engine import Engine, HubSettings
from buildberry.hub.store import Store
from buildberry.screens import part
from buildberry.screens.keep import Screens
from buildberry.screens.messages import ScreenArrived, SharingEnded, SharingGoesOn
from buildberry.screens.saved import ScreensSettings
from buildberry.settings import load

HUB = HubSettings(port=8790, pages="", last_words_seconds=0.05, busy_load=1000, busy_memory_mb=0)
AGENT = Author(kind="agent")
PERSON = Author(kind="person", name="Riya")
"""Only a person settles a decision, such as by saying so aloud."""


def picture(codec: str = "mjpeg", width: int = 160, height: int = 90, shade: int = 120) -> bytes:
    """A made-up picture of one colour, as the add-on would send it."""
    pixels = "yuvj420p" if codec == "mjpeg" else "yuv420p"
    context = av.CodecContext.create(codec, "w")
    context.width, context.height, context.pix_fmt, context.time_base = width, height, pixels, Fraction(1, 1)
    frame = av.VideoFrame.from_ndarray(np.full((height, width, 3), shade, np.uint8), format="rgb24")
    frame = frame.reformat(format=pixels)
    frame.pts = 0
    return b"".join(bytes(packet) for packet in [*context.encode(frame), *context.encode(None)])


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in os.environ:
        if name.startswith("BUILDBERRY_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("BUILDBERRY_DATA", str(tmp_path / "data"))
    return tmp_path / "data"


class Program:
    """The hub and this part. The meeting's clock moves only when the test says, and there's no other clock."""

    def __init__(self) -> None:
        self.bus = Bus()
        self.store = Store()
        self.engine = Engine(self.bus, self.store, HUB, ("meet", "table"))
        self.screens = Screens(self.bus, load("screens", ScreensSettings), clock=lambda: 0.0)
        self.shown: list[ScreenShown] = []
        self.meeting: Meeting | None = None
        self._cards = 0
        self._running = [
            asyncio.create_task(part.follow(self.bus, self.screens)),
            asyncio.create_task(self.engine.run()),
            asyncio.create_task(self._watch(self.bus.subscribe(ScreenShown))),
        ]

    async def _watch(self, messages: "Subscription[ScreenShown]") -> None:
        async for message in messages:
            self.shown.append(message)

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

    async def start(self, mode: str = "meet") -> Meeting:
        await self.publish(ServiceHealth(name="room", label="Room", state="ok", note=""))
        await self.publish(StartMeeting(request=f"start-{mode}", mode=mode, title="Checkout", everyone_agreed=True))
        self.meeting = self.engine.snapshot().meeting
        assert self.meeting is not None
        return self.meeting

    async def reach(self, at: int) -> None:
        await self.publish(SoundReached(at=at))

    async def screen(self, at: int, shade: int = 120) -> None:
        """The screen changed then."""
        assert self.meeting is not None
        await self.reach(at)
        await self.publish(
            ScreenArrived(meeting=self.meeting.id, picture=picture(shade=shade), kind="jpeg", width=160, height=90)
        )

    async def still(self, at: int) -> None:
        assert self.meeting is not None
        await self.reach(at)
        await self.publish(SharingGoesOn(meeting=self.meeting.id))

    async def stopped(self, at: int) -> None:
        assert self.meeting is not None
        await self.reach(at)
        await self.publish(SharingEnded(meeting=self.meeting.id))

    async def say(self, number: int, start: int, end: int, text: str = "Yeh button chhota karna hai") -> str:
        line = Line(id=f"line-{number}", speaker=None, text=text, start=start, end=end, settled=True)
        await self.publish(Heard(at=end, line=line))
        return line.id

    async def card(self, kind: CardKind, *lines: str, at: int | None = None) -> str:
        """The agent puts a card on the board for these lines."""
        if at is not None:
            await self.reach(at)
        self._cards += 1
        name = f"card-{self._cards}"
        action = AddCard(card=name, kind=kind, text=f"Card {self._cards}")
        author = PERSON if kind == "decision" else AGENT
        await self.publish(StepsProposed(author=author, lines=lines, actions=(action,)))
        assert name in {card.id for card in self.engine.snapshot().board.cards}
        return name

    async def change(self, card: str, kind: CardKind) -> None:
        action = ChangeCard(card=card, changes=CardChanges(kind=kind))
        await self.publish(StepsProposed(author=PERSON, lines=(), actions=(action,)))
        assert {card.id: card.kind for card in self.engine.snapshot().board.cards}[card] == kind


@pytest.fixture
async def program(data: Path) -> AsyncIterator[Program]:
    program = Program()
    await asyncio.sleep(0)
    yield program
    await program.stop()
