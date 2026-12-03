"""The hub, the notes, the hand, the repo and the part under test, all real. The test says what the judge replies."""

import asyncio
import json
import os
import subprocess
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx2
import pytest

from buildberry.bus import Bus
from buildberry.claude import client
from buildberry.claude.pretend import Reply, Server
from buildberry.conflicts import follow as comparing
from buildberry.conflicts import part as conflicts_part
from buildberry.conflicts.compare import SETTLED
from buildberry.contracts.base import Pattern
from buildberry.contracts.decision import DecisionRecord, PrivateDecision, SharedDecision
from buildberry.contracts.events import (
    AnswerConflict,
    ConflictChoice,
    ConflictQuestion,
    FromPageEvent,
    Meeting,
    Refused,
    StepRequest,
    UndoRequest,
)
from buildberry.contracts.inside import RecordWritten
from buildberry.contracts.steps import AddCard, Card, CardChanges, CardLink, ChangeCard, StepAction
from buildberry.hand import part as hand_part
from buildberry.hub.engine import Engine, HubSettings, Page
from buildberry.hub.state import State
from buildberry.hub.store import Store
from buildberry.notes import follow as writing
from buildberry.notes import part as notes_part
from buildberry.publish import part as publish_part
from buildberry.publish import publisher

HUB = HubSettings(port=8790, pages="", last_words_seconds=0.05, busy_load=1000, busy_memory_mb=0)
REST = "REST for the API"
GRAPHQL = "GraphQL for everything"


class Judge(Server):
    """Replies to every statement with what `replies_to` has for it, and to others that nothing is wrong."""

    def __init__(self) -> None:
        super().__init__()
        self.replies_to: dict[str, Any] = {GRAPHQL: against("decision-rest-for-the-api")}
        self.judged: list[str] = []
        self.compared_with: list[list[str]] = []
        self.looks: dict[str, Any] = {}
        """What the second look at an older decision gives, by its title."""
        self.looked_at: list[str] = []
        self.goes_on = asyncio.Event()
        self.goes_on.set()

    async def _handle(self, request: httpx2.Request) -> httpx2.Response:
        *stables, asked = (json.loads(one["text"]) for one in json.loads(request.content)["messages"][0]["content"])
        if not stables:
            title = asked["older"]["title"]
            self.looked_at.append(title)
            look = self.looks.get(title, {"reason": "Both can hold.", "clash": False})
            self.replies = [Reply((json.dumps(look),)) if isinstance(look, dict) else look]
            return await super()._handle(request)
        (stable,) = stables
        said = asked.get("said", asked.get("title", "")).removeprefix(SETTLED.format(new=""))
        self.judged.append(said)
        self.compared_with.append([decision["id"] for decision in stable["decisions"]])
        await self.goes_on.wait()
        reply = self.replies_to.get(said, {"against": []})
        self.replies = [Reply((json.dumps(reply),)) if isinstance(reply, dict) else reply]
        return await super()._handle(request)


def against(*decisions: str, decision_words: str = "REST", said_words: str = "GraphQL", sure: bool = True) -> Any:
    """What the judge replies to a statement that goes against these."""
    same = {"decision_words": decision_words, "said_words": said_words, "reason": "One is REST, the other GraphQL."}
    return {"against": [same | {"decision": decision, "sure": sure} for decision in decisions]}


def decided(title: str, **values: Any) -> DecisionRecord:
    """A decision from an earlier meeting."""
    shared: dict[str, Any] = {
        "id": f"decision-{title.lower().replace(' ', '-')}",
        "title": title,
        "choice": f"{title}.",
        "why": "",
        "status": "final",
        "decided_at": datetime(2026, 11, 23, 15, tzinfo=UTC),
        "meeting_id": "meeting-earlier",
    }
    return DecisionRecord(shared=SharedDecision(**shared | values), private=PrivateDecision())


class OpenPage:
    """What one page was told."""

    def __init__(self, page: Page) -> None:
        self.page = page
        self._got: list[dict[str, Any]] = []

    @property
    def got(self) -> list[dict[str, Any]]:
        while self.page._kept or self.page._waiting:
            self._got.append(json.loads((self.page._kept or self.page._waiting).popleft()))
        return self._got

    def about(self, *types: str) -> list[dict[str, Any]]:
        return [event for event in self.got if event["type"] in types]

    @property
    def refusals(self) -> list[Refused]:
        return [Refused.model_validate(event) for event in self.about("refused")]


def git(folder: Path, *arguments: str) -> str:
    return subprocess.run(["git", *arguments], cwd=folder, check=True, capture_output=True, text=True).stdout.strip()


class Room:
    """One run of the program, with a meeting that's on."""

    def __init__(self, repo: Path) -> None:
        self.judge = Judge()
        self._repo = repo
        self.bus = Bus()
        self.store = Store()
        if self.store.latest().meeting is None:
            meeting = Meeting(
                id="meeting-api",
                title="API",
                mode="table",
                people=("Asha", "Kabir"),
                words=(),
                began_at=datetime(2026, 12, 2, 15, tzinfo=UTC),
                length=None,
            )
            with self.store.in_one_piece():
                self.store.save(State(), State(meeting=meeting))
        self.heard = self.bus.subscribe(Pattern)
        self.engine = Engine(self.bus, self.store, HUB)
        self._running = [
            asyncio.create_task(self.engine.run()),
            asyncio.create_task(publish_part.run(self.bus)),
            *(
                asyncio.create_task(part.run(self.bus, self.judge.claude))
                for part in (notes_part, hand_part, conflicts_part)
            ),
        ]
        self._requests = 0

    async def stop(self) -> None:
        for task in self._running:
            task.cancel()
        await asyncio.gather(*self._running, return_exceptions=True)
        self.store.close()

    def open_page(self) -> OpenPage:
        return OpenPage(self.engine.join())

    async def publish(self, *messages: Pattern) -> None:
        for message in messages:
            self.bus.publish(message)
        await self.quiet()

    async def quiet(self) -> None:
        """Let everybody finish, as long as the judge isn't held up."""
        for _ in range(3):
            await asyncio.sleep(0.02)

    async def until(self, right: Callable[[], object]) -> None:
        async with asyncio.timeout(20):
            while not right():  # noqa: ASYNC110, the repo can only be asked again and again
                await asyncio.sleep(0.01)

    # What people do

    async def ask(self, page: OpenPage, kind: type[FromPageEvent], **values: Any) -> None:
        self._requests += 1
        request = kind(request=f"test-{id(self)}-{self._requests}", **values)
        self.engine.read(page.page, request.model_dump_json())
        await self.quiet()

    async def step(self, *actions: StepAction, by: str | None = "Asha") -> None:
        await self.ask(self.open_page(), StepRequest, by=by, actions=actions)

    async def add(self, name: str, text: str, kind: Any = "idea", **values: Any) -> None:
        await self.step(AddCard(card=f"card-{name}", kind=kind, text=text, **values))

    async def settle(self, name: str) -> None:
        """Somebody taps Final."""
        await self.step(ChangeCard(card=f"card-{name}", changes=CardChanges(kind="decision")))

    async def undo(self, step: int, page: OpenPage | None = None) -> None:
        await self.ask(page or self.open_page(), UndoRequest, by="Asha", step=step)

    async def answer(self, choice: ConflictChoice, page: OpenPage | None = None, by: str | None = "Kabir") -> None:
        values = {"question": self.question.id, "answer": choice}
        await self.ask(page or self.open_page(), AnswerConflict, by=by, **values)

    async def rest_then_graphql(self) -> None:
        """Both in this meeting. The question is open after this."""
        await self.add("rest", REST)
        await self.settle("rest")
        await self.until(lambda: "rest-for-the-api" in self.repo)
        await self.add("graphql", GRAPHQL)
        await self.settle("graphql")
        await self.until(lambda: self.questions)
        await self.until(lambda: "graphql-for-everything" in self.repo)

    # What came of it

    @property
    def cards(self) -> dict[str, Card]:
        return {card.id.removeprefix("card-"): card for card in self.engine.snapshot().board.cards}

    @property
    def links(self) -> list[CardLink]:
        """Those that people see, between decisions."""
        links = self.engine.snapshot().board.links
        return [link for link in links if link.withdrawn is None and link.kind in ("replaces", "conflicts_with")]

    @property
    def last_step(self) -> int:
        return self.engine.snapshot().board.last_step

    @property
    def questions(self) -> tuple[ConflictQuestion, ...]:
        return self.engine.snapshot().conflict_questions

    @property
    def question(self) -> ConflictQuestion:
        (question,) = self.questions
        return question

    @property
    def records(self) -> dict[str, SharedDecision]:
        return {name.removeprefix("decision-"): one.shared for name, one in self.engine.records().items()}

    @property
    def repo(self) -> dict[str, SharedDecision]:
        """The decisions in the project's repo, as the pull request check reads them."""
        if not git(self._repo, "for-each-ref", "refs/heads/main"):
            return {}
        found = {}
        for path in git(self._repo, "ls-tree", "-r", "--name-only", "main").splitlines():
            if path.startswith(".buildberry/decisions/decision-"):
                decision = SharedDecision.model_validate_json(git(self._repo, "show", f"main:{path}"))
                found[decision.id.removeprefix("decision-")] = decision
        return found

    async def saved_everywhere(self, right: Callable[[dict[str, SharedDecision]], object]) -> None:
        """Wait until this is true for the records, and for the files in the project's repo."""
        await self.until(lambda: right(self.records) and right(self.repo))

    async def write(self, *records: DecisionRecord) -> None:
        await self.publish(*(RecordWritten(record=record) for record in records))


@pytest.fixture(autouse=True)
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Nothing of this computer's own settings, hardly any waiting, and the project's repo in a folder."""
    for name in os.environ:
        if name.startswith(("BUILDBERRY_", "GIT_")):
            monkeypatch.delenv(name)
    (tmp_path / "gitconfig").write_text("[user]\nname = Server\nemail = server@example.com\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    address = tmp_path / "project.git"
    git(tmp_path, "init", "--quiet", "--bare", "--initial-branch=main", str(address))
    git(tmp_path, "clone", "--quiet", str(address), str(tmp_path / "first"))
    git(tmp_path / "first", "commit", "--quiet", "--allow-empty", "--message", "A shop")
    git(tmp_path / "first", "push", "--quiet", "origin", "HEAD:main")
    monkeypatch.setenv("BUILDBERRY_PROJECT_REPO", str(address))
    monkeypatch.setenv("BUILDBERRY_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("BUILDBERRY_CLAUDE_KEY", "sk-made-up-key")
    monkeypatch.setattr(client, "FIRST_WAIT", 0.0)
    monkeypatch.setattr(writing, "TOGETHER", 0.0)
    monkeypatch.setattr(comparing, "TOGETHER", 0.005)
    monkeypatch.setattr(publisher, "TOGETHER", 0.02)
    monkeypatch.setattr(publisher, "FIRST_PAUSE", 0.05)
    monkeypatch.setattr(publisher, "LONGEST_PAUSE", 0.1)
    return address


type OpenRoom = Callable[[], Room]


@pytest.fixture
async def open_room(repo: Path) -> AsyncIterator[OpenRoom]:
    """Starts the program, always with the same data folder."""
    opened: list[Room] = []

    def open_one() -> Room:
        opened.append(Room(repo))
        return opened[-1]

    yield open_one
    for room in opened:
        await room.stop()


@pytest.fixture
async def room(open_room: OpenRoom) -> Room:
    room = open_room()
    await room.quiet()
    return room
