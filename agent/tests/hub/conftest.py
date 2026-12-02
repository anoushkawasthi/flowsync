"""A hub under test, and a page that follows it as the real pages do: it only puts things where their ID is."""

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import pytest
from pydantic import TypeAdapter

from buildberry.bus import Bus, Subscription
from buildberry.contracts.base import Pattern
from buildberry.contracts.events import Feature, FromPageEvent, Heard, Line, Refused, Snapshot, StartMeeting
from buildberry.contracts.inside import StepsProposed
from buildberry.contracts.steps import AddCard, Author, StepAction
from buildberry.hub.engine import Engine, HubSettings, Page
from buildberry.hub.store import Store

AGENT = Author(kind="agent")
ALL: tuple[Feature, ...] = ("table", "meet", "recordings", "final_question", "ask", "hand", "voice")
SETTINGS = HubSettings(port=8790, pages="", last_words_seconds=0.05, busy_load=1000, busy_memory_mb=0)


class Follower:
    """What a page shows, worked out from nothing but the messages it got."""

    def __init__(self) -> None:
        self.got: list[dict[str, Any]] = []
        self.shown: dict[str, Any] = {}

    def follow(self, text: str) -> dict[str, Any]:
        event: dict[str, Any] = json.loads(text)
        self.got.append(event)
        shown = self.shown
        match event["type"]:
            case "snapshot":
                self.shown = {
                    "meeting": event["meeting"],
                    "last_step": event["board"]["last_step"],
                    "cards": _by_id(event["board"]["cards"]),
                    "links": _by_id(event["board"]["links"]),
                    "speakers": _by_id(event["speakers"]),
                    "lines": _by_id(event["lines"]),
                    "gaps": {gap["start"]: gap for gap in event["gaps"]},
                    "suggestions": _by_id(event["suggestions"]),
                    "questions": _by_id(event["final_questions"]),
                    "hand": event["hand"],
                    "answers": _by_id(event["answers"]),
                    "agent": event["agent"],
                }
            case "step":
                shown["last_step"] = event["step"]["number"]
                shown["cards"] |= _by_id(event["cards"])
                shown["links"] |= _by_id(event["links"])
            case "heard":
                shown["lines"][event["line"]["id"]] = event["line"]
            case "speakers":
                shown["speakers"] = _by_id(event["speakers"])
            case "gap":
                shown["gaps"][event["gap"]["start"]] = event["gap"]
            case "suggestion":
                shown["suggestions"].pop(event["suggestion"]["id"], None)
                if event["suggestion"]["state"] == "open":
                    shown["suggestions"][event["suggestion"]["id"]] = event["suggestion"]
            case "final_question":
                shown["questions"][event["question"]["id"]] = event["question"]
            case "final_answer":
                del shown["questions"][event["question"]]
            case "hand_up":
                shown["hand"] = event["hand"]
            case "hand_down":
                assert shown["hand"]["id"] == event["hand"]
                shown["hand"] = None
            case "answer":
                shown["answers"][event["answer"]["id"]] = event["answer"]
            case "agent":
                shown["agent"] = event["state"]
        return event

    def types(self) -> list[str]:
        return [event["type"] for event in self.got]


def _by_id(things: list[dict[str, Any]]) -> dict[str, Any]:
    return {thing["id"]: thing for thing in things}


def shown_by(snapshot: Snapshot) -> dict[str, Any]:
    """What a page shows that got only this snapshot."""
    page = Follower()
    page.follow(snapshot.model_dump_json())
    return page.shown


class OpenPage(Follower):
    def __init__(self, page: Page) -> None:
        super().__init__()
        self.page = page

    def catch_up(self) -> None:
        while self.page._kept or self.page._waiting:
            self.follow((self.page._kept or self.page._waiting).popleft())

    @property
    def refusals(self) -> list[Refused]:
        self.catch_up()
        return [TypeAdapter(Refused).validate_python(event) for event in self.got if event["type"] == "refused"]


class Hub:
    """The engine, running, with other parts' messages published by the test."""

    def __init__(self, data: Path, features: tuple[Feature, ...]) -> None:
        self.bus = Bus()
        self.store = Store(data)
        self.engine = Engine(self.bus, self.store, SETTINGS, features)
        self.heard: Subscription[Any] = self.bus.subscribe(Pattern)
        """Everything that's published."""
        self._running = asyncio.create_task(self.engine.run())
        self._requests = 0

    async def stop(self) -> None:
        """As suddenly as a kill: nothing is tidied up."""
        self._running.cancel()
        await asyncio.gather(self._running, return_exceptions=True)
        self.store.close()

    async def publish(self, *messages: Pattern) -> None:
        for message in messages:
            self.bus.publish(message)
        await self.rest()

    async def rest(self) -> None:
        """Let the engine take everything that's waiting."""
        for _ in range(5):
            await asyncio.sleep(0)

    def open_page(self) -> OpenPage:
        page = OpenPage(self.engine.join())
        page.catch_up()
        return page

    async def ask(self, page: OpenPage, kind: type[FromPageEvent], **values: Any) -> str:
        self._requests += 1
        request = kind(request=f"test-{id(self)}-{self._requests}", **values)
        await self.send(page, request)
        return request.request

    async def send(self, page: OpenPage, request: FromPageEvent) -> None:
        self.engine.read(page.page, request.model_dump_json())
        await self.rest()
        page.catch_up()

    async def start(self, page: OpenPage) -> None:
        await self.ask(page, StartMeeting, mode="table", title="Orders", people=("Asha",), everyone_agreed=True)
        assert page.shown["meeting"]["length"] is None

    async def hear(self, number: int, text: str = "Haan", settled: bool = True, speaker: str | None = None) -> None:
        start = number * 1000
        line = Line(id=f"line-{number}", speaker=speaker, text=text, start=start, end=start + 900, settled=settled)
        await self.publish(Heard(at=start + 950, line=line))

    async def propose(self, *actions: StepAction, lines: tuple[str, ...] = (), author: Author = AGENT) -> None:
        await self.publish(StepsProposed(author=author, lines=lines, actions=actions))

    async def said(self, *kinds: type[Pattern]) -> list[Any]:
        """Everything of these kinds that was published since the last time."""
        said = []
        while not self.heard._waiting.empty():
            said.append(await anext(self.heard))
        return [message for message in said if not kinds or isinstance(message, kinds)]


type StartHub = Callable[..., Hub]


@pytest.fixture
async def start_hub(tmp_path: Path) -> AsyncIterator[StartHub]:
    """Starts a hub, always with the same data folder."""
    started: list[Hub] = []

    def start(features: tuple[Feature, ...] = ALL) -> Hub:
        started.append(Hub(tmp_path, features))
        return started[-1]

    yield start
    for hub in started:
        await hub.stop()


@pytest.fixture
async def hub(start_hub: StartHub) -> Hub:
    """A hub in a meeting, with one idea on the board and the line it came from."""
    hub = start_hub()
    await hub.start(hub.open_page())
    await hub.hear(1)
    await hub.propose(AddCard(card="card-a", kind="idea", text="A"), lines=("line-1",))
    return hub


@pytest.fixture
def page(hub: Hub) -> OpenPage:
    return hub.open_page()


@pytest.fixture
def new_follower() -> type[Follower]:
    return Follower
