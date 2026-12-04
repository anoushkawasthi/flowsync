"""The hub and the part under test are the real ones, and so is the script in the sheet. Google and Claude are made up.

`google.mjs` runs the script on a spreadsheet that's only in memory, and answers like Google does.
"""

import asyncio
import json
import os
import shutil
import subprocess
from collections.abc import AsyncIterator, Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx2
import pytest

from buildberry.bus import Bus
from buildberry.claude import client
from buildberry.claude.pretend import Reply, Server
from buildberry.contracts.decision import DecisionMoment, DecisionRecord, PrivateDecision, SharedDecision
from buildberry.contracts.events import Heard, Line, Meeting, ServiceHealth, Speaker, Speakers, StepMade, UndoRequest
from buildberry.contracts.inside import RecordWritten, StepsProposed
from buildberry.contracts.steps import AddCard, Author, Card, CardChanges, ChangeCard, StepAction
from buildberry.hub.engine import Engine, HubSettings
from buildberry.hub.state import State
from buildberry.hub.store import Store
from buildberry.tracker import keeper, part
from buildberry.tracker.sheet import script

HUB = HubSettings(port=8790, pages="", last_words_seconds=0.05, busy_load=1000, busy_memory_mb=0)
SECRET = "made-up-secret"
NOTHING_SAID = {"product": None, "team": None, "priority": None}


class Google:
    """What people do in the sheet, and what they see."""

    def __init__(self, address: str) -> None:
        self._top = address
        self.address = f"{address}/macros/s/made-up/exec"

    def do(self, name: str, *given: Any) -> Any:
        response = httpx2.post(f"{self._top}/test", json={"name": name, "given": given})
        assert response.status_code == 200, response.text
        return response.json()

    @property
    def jobs(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = self.do("see", "Jobs")
        return rows

    @property
    def decisions(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = self.do("see", "Decisions")
        return rows

    def job(self, start: str) -> dict[str, Any]:
        """The one row whose ID ends with this card."""
        (row,) = [row for row in self.jobs if row["ID"].endswith(f"/card-{start}")]
        return row

    def edit_job(self, card: str, head: str, value: Any) -> None:
        numbers = [number for number, row in enumerate(self.jobs) if row["ID"].endswith(f"/card-{card}")]
        self.do("edit", "Jobs", numbers[0], head, value)

    def type_decision(self, number: int = 0, **cells: str) -> None:
        """Somebody types into a row of Decisions, State last."""
        for head in sorted(cells, key=lambda head: head == "State"):
            self.do("edit", "Decisions", number, head, cells[head])

    def add_to_list(self, head: str, *values: str) -> None:
        for number, value in enumerate(values):
            self.do("edit", "Lists", number, head, value)


class Picker(Server):
    """Claude, for what a job's lines say, and for what a typed decision goes against."""

    def __init__(self) -> None:
        super().__init__()
        self.said: dict[str, dict[str, Any]] = {}
        self.jobs: list[dict[str, Any]] = []
        """What was asked about each job."""
        self.clash: dict[str, Any] | int = {"against": []}
        self.compared = 0
        self.goes_on = asyncio.Event()
        self.goes_on.set()

    async def _handle(self, request: httpx2.Request) -> httpx2.Response:
        asked = json.loads(json.loads(request.content)["messages"][0]["content"][-1]["text"])
        if "job" not in asked:
            self.compared += 1
            await self.goes_on.wait()
            self.replies = [self.clash if isinstance(self.clash, int) else Reply((json.dumps(self.clash),))]
            return await super()._handle(request)
        self.jobs.append(asked)
        self.replies = [Reply((json.dumps(NOTHING_SAID | self.said.get(asked["job"], {})),))]
        return await super()._handle(request)


class Room:
    """One run of the program, with a meeting that's on."""

    def __init__(self) -> None:
        self.picker = Picker()
        self.bus = Bus()
        self.store = Store()
        if self.store.latest().meeting is None:
            self.save_meeting("meeting-app", "App")
        self.told = self.bus.subscribe(ServiceHealth)
        self.steps = self.bus.subscribe(StepMade)
        self.engine = Engine(self.bus, self.store, HUB)
        self._running = [
            asyncio.create_task(part.run(self.bus, self.picker.claude)),
            asyncio.create_task(self.engine.run()),
        ]
        self._lines = len(self.engine.snapshot().lines)
        self._requests = 0

    def save_meeting(self, name: str, title: str, **values: Any) -> None:
        meeting = {
            "id": name,
            "title": title,
            "mode": "table",
            "people": ("Asha", "Kunal"),
            "words": (),
            "began_at": datetime(2026, 12, 3, 9, 30, tzinfo=UTC),
            "length": None,
        }
        with self.store.in_one_piece():
            self.store.save(State(), State(meeting=Meeting.model_validate(meeting | values)))

    async def stop(self) -> None:
        for task in self._running:
            task.cancel()
        await asyncio.gather(*self._running, return_exceptions=True)
        self.store.close()

    async def until(self, right: Callable[[], object], seconds: float = 10) -> None:
        """Wait for something in the sheet, which can only be asked again and again."""
        try:
            async with asyncio.timeout(seconds):
                while not await asyncio.to_thread(right):  # noqa: ASYNC110
                    await asyncio.sleep(0.01)
        except TimeoutError:
            raise AssertionError("it never came to that") from None

    async def looked(self, google: Google, times: int = 2) -> None:
        """Wait until the program has been at the sheet again, with everything that was there to do."""
        before = google.do("posts")
        await self.until(lambda: google.do("posts") >= before + times)

    async def say(self, *words: str, who: str = "Asha") -> tuple[str, ...]:
        lines = []
        self.bus.publish(Speakers(at=None, speakers=(Speaker(id=f"speaker-{who.lower()}", name=who),)))
        for text in words:
            self._lines += 1
            start = self._lines * 60_000
            speaker = f"speaker-{who.lower()}"
            line = Line(
                id=f"line-{self._lines}", speaker=speaker, text=text, start=start, end=start + 900, settled=True
            )
            self.bus.publish(Heard(at=start + 950, line=line))
            lines.append(line.id)
        await asyncio.sleep(0.02)
        return tuple(lines)

    async def note(self, *actions: StepAction, lines: tuple[str, ...] = ()) -> None:
        """The agent writes on the board."""
        self.bus.publish(StepsProposed(author=Author(kind="agent"), lines=lines, actions=actions))
        await asyncio.sleep(0.02)

    async def job(self, name: str, text: str, *said: str, **values: Any) -> None:
        """Somebody gives a job, and the agent notes it."""
        lines = await self.say(*said or (text,))
        await self.note(AddCard(card=f"card-{name}", kind="job", text=text, **values), lines=lines)

    async def change(self, name: str, by: str = "agent", **changes: Any) -> None:
        step = ChangeCard(card=f"card-{name}", changes=CardChanges(**changes))
        self.bus.publish(StepsProposed(author=Author.model_validate({"kind": by}), lines=(), actions=(step,)))
        await asyncio.sleep(0.02)

    async def undo(self, step: int) -> None:
        self._requests += 1
        self.bus.publish(UndoRequest(request=f"undo-{id(self)}-{self._requests}", by="Asha", step=step))
        await asyncio.sleep(0.02)

    async def decide(self, name: str, choice: str, status: str = "final", **values: Any) -> None:
        """What the notes write when a decision is made final, and when it changes."""
        shared = {
            "id": f"decision-{name}",
            "title": choice,
            "choice": choice,
            "why": "It's cheaper.",
            "status": status,
            "decided_at": datetime(2026, 12, 3, 20, 0, tzinfo=UTC),
            "meeting_id": "meeting-app",
        }
        moment = DecisionMoment(words="Haan, final", speaker="Asha", start=1, end=2, clip=None, no_clip="no_sound")
        self.bus.publish(
            RecordWritten(
                record=DecisionRecord(
                    shared=SharedDecision.model_validate(shared | values), private=PrivateDecision(moment=moment)
                )
            )
        )
        await asyncio.sleep(0.02)

    def card(self, name: str) -> Card:
        return next(card for card in self.engine.snapshot().board.cards if card.id == f"card-{name}")

    async def health(self) -> list[ServiceHealth]:
        """What was said of the sheet since the last time."""
        said: list[ServiceHealth] = []
        while not self.told._waiting.empty():
            said.append(await anext(self.told))
        return said


@pytest.fixture(autouse=True)
def own_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Nothing of this computer's own settings, and hardly any waiting."""
    for name in os.environ:
        if name.startswith("BUILDBERRY_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("BUILDBERRY_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("BUILDBERRY_CLAUDE_KEY", "sk-made-up-key")
    monkeypatch.setenv("BUILDBERRY_SHEET_URL", "")
    monkeypatch.setenv("BUILDBERRY_SHEET_SECRET", SECRET)
    monkeypatch.setenv("BUILDBERRY_TRACKER_MEETING_SECONDS", "0.03")
    monkeypatch.setenv("BUILDBERRY_TRACKER_OTHER_SECONDS", "0.03")
    monkeypatch.setenv("BUILDBERRY_TRACKER_ADDRESS", "https://board.example.ts.net")
    monkeypatch.setattr(client, "FIRST_WAIT", 0.0)
    monkeypatch.setattr(keeper, "TOGETHER", 0.01)
    monkeypatch.setattr(keeper, "STILL", 0.0)
    monkeypatch.setattr(keeper, "FIRST_PAUSE", 0.05)
    monkeypatch.setattr(keeper, "LONGEST_PAUSE", 0.1)


@pytest.fixture
def new_google(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Google]:
    """A new spreadsheet, with the script pasted and deployed."""
    node = shutil.which("node")
    assert node, "these tests run the sheet's script in Node"
    (tmp_path / "script.gs").write_text(script(SECRET), encoding="utf-8")
    command = [node, str(Path(__file__).with_name("google.mjs")), str(tmp_path / "script.gs")]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as running:
        assert running.stdout and running.stdin
        google = Google(running.stdout.readline().strip())
        monkeypatch.setenv("BUILDBERRY_SHEET_URL", google.address)
        yield google
        running.stdin.close()


@pytest.fixture
def google(new_google: Google) -> Google:
    """A spreadsheet that's ready."""
    new_google.do("setup")
    return new_google


type OpenRoom = Callable[[], Room]


@pytest.fixture
async def open_room() -> AsyncIterator[OpenRoom]:
    """Starts the program, always with the same data folder."""
    opened: list[Room] = []

    def open_one() -> Room:
        opened.append(Room())
        return opened[-1]

    yield open_one
    for room in opened:
        await room.stop()


@pytest.fixture
async def room(google: Google, open_room: OpenRoom) -> Room:
    room = open_room()
    await room.until(lambda: google.do("posts") > 0)
    return room
