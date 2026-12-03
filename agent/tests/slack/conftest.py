"""A made-up Slack, the real hub, and a made-up Claude. No key, and no network."""

import asyncio
import json
import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl

import httpx2
import pytest

from buildberry.bus import Bus
from buildberry.claude.pretend import Reply, Server
from buildberry.contracts.base import Pattern
from buildberry.contracts.decision import DecisionRecord, PrivateDecision, SharedDecision
from buildberry.contracts.events import ServiceHealth
from buildberry.contracts.inside import RecordWritten
from buildberry.hub.engine import Engine, HubSettings
from buildberry.hub.store import Store
from buildberry.slack import part, web

HUB = HubSettings(port=8790, pages="", last_words_seconds=0.05, busy_load=1000, busy_memory_mb=0)
ADDRESS = "https://team.example"
CHANNEL = "C0TEAM"
THREAD = "1764763200.000100"
ME = "U0AGENT"
LINK = "https://team.slack.com/archives/C0TEAM/p1764763200000100"
APP_TOKEN = "xapp-1-made-up-app-token"
BOT_TOKEN = "xoxb-made-up-bot-token"

PEOPLE = {"U0RIYA": "Riya Sharma", "U0KABIR": "Kabir", "U0MEERA": "Meera Iyer"}
"""Made-up people of the workspace."""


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


def to_save(title: str, choice: str, why: str = "", rejected: tuple[tuple[str, str], ...] = ()) -> dict[str, Any]:
    """Claude's reply for a thread that settles something."""
    return {
        "kind": "save",
        "title": title,
        "choice": choice,
        "why": why,
        "rejected": [{"option": option, "why": reason} for option, reason in rejected],
        "text": "",
        "records": [],
    }


def to_answer(text: str, *records: str, kind: str = "answer") -> dict[str, Any]:
    empty = {"title": "", "choice": "", "why": "", "rejected": []}
    return {"kind": kind, **empty, "text": text, "records": list(records)}


class Claude(Server):
    """Replies to a thread with `thread`, and to a comparison with `clash`, by the prompt it was sent."""

    def __init__(self) -> None:
        super().__init__()
        self.thread: Any = to_save("Sessions in Postgres", "We keep sessions in Postgres.")
        self.clash: Any = {"against": []}
        self.read: list[dict[str, Any]] = []
        """The data of each thread it was given."""
        self.stable: list[dict[str, Any]] = []
        self.prompts: list[str] = []
        self.goes_on = asyncio.Event()
        self.goes_on.set()

    async def _handle(self, request: httpx2.Request) -> httpx2.Response:
        asked = json.loads(request.content)
        system = asked["system"]
        system = " ".join(one["text"] for one in system) if isinstance(system, list) else system
        self.prompts.append(system)
        texts = [json.loads(one["text"]) for one in asked["messages"][0]["content"]]
        if "Slack thread" in system:
            self.stable.append(texts[0])
            self.read.append(texts[-1])
            await self.goes_on.wait()
            reply = self.thread
        else:
            reply = self.clash
        self.replies = [Reply((json.dumps(reply),)) if isinstance(reply, dict) else reply]
        return await super()._handle(request)


class Socket:
    def __init__(self, slack: "Slack") -> None:
        self._slack = slack

    async def send(self, message: str) -> None:
        self._slack.acks.append(json.loads(message)["envelope_id"])

    def __aiter__(self) -> AsyncIterator[str]:
        return self._read()

    async def _read(self) -> AsyncIterator[str]:
        while True:
            envelope = await self._slack.envelopes.get()
            if envelope is None:
                return
            yield json.dumps(envelope)


class Slack:
    """The Web API and Socket Mode, for one workspace with one channel."""

    def __init__(self) -> None:
        self.messages: list[dict[str, Any]] = [
            {"ts": THREAD, "user": "U0RIYA", "text": "Sessions: Redis ya Postgres? <@U0KABIR> kya bolte ho"},
            {"ts": "1764763260.000200", "user": "U0KABIR", "text": "Postgres, we run it anyway. Redis is extra"},
            {"ts": "1764763320.000300", "user": "U0RIYA", "text": f"Theek hai, Postgres. <@{ME}> save this"},
        ]
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.shown: dict[str, tuple[str, list[dict[str, Any]]]] = {}
        """What each of the agent's messages says now, by its `ts`."""
        self.posted: list[str] = []
        self.told: list[tuple[str, str]] = []
        """Lines that only one person sees: to whom, and what."""
        self.envelopes: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        self.acks: list[str] = []
        self.opened = 0
        self.refuse: dict[str, str] = {}
        """Methods that fail, with Slack's error code."""
        self.down = 0
        """How many connections fail before one works."""
        self._numbers = iter(range(1, 10_000))
        self.headers: list[httpx2.Headers] = []

    async def handle(self, request: httpx2.Request) -> httpx2.Response:
        method = request.url.path.removeprefix("/api/")
        values: dict[str, Any] = dict(parse_qsl(request.content.decode()))
        for name in ("blocks",):
            if name in values:
                values[name] = json.loads(values[name])
        self.calls.append((method, values))
        self.headers.append(request.headers)
        if method in self.refuse:
            return httpx2.Response(200, json={"ok": False, "error": self.refuse[method]})
        return httpx2.Response(200, json={"ok": True, **self._reply(method, values)})

    def _reply(self, method: str, values: dict[str, Any]) -> dict[str, Any]:
        match method:
            case "auth.test":
                return {"user_id": ME}
            case "apps.connections.open":
                return {"url": "wss://made-up.slack/link"}
            case "conversations.replies":
                return {"messages": self.messages, "has_more": False}
            case "users.info":
                name = PEOPLE[values["user"]]
                return {"user": {"name": name.split()[0].lower(), "real_name": name, "profile": {"real_name": name}}}
            case "chat.postMessage":
                ts = f"1764770000.{next(self._numbers):06d}"
                self.posted.append(ts)
                self.shown[ts] = (values["text"], values["blocks"])
                return {"ts": ts}
            case "chat.update":
                self.shown[values["ts"]] = (values["text"], values["blocks"])
                return {"ts": values["ts"]}
            case "chat.postEphemeral":
                self.told.append((values["user"], values["text"]))
                return {"message_ts": "1764770000.999999"}
            case "chat.getPermalink":
                return {"permalink": LINK}
        raise AssertionError(f"the agent called {method}")

    @asynccontextmanager
    async def connect(self, url: str) -> AsyncIterator[Socket]:
        assert url == "wss://made-up.slack/link"
        if self.down:
            self.down -= 1
            raise OSError("made up")
        self.opened += 1
        yield Socket(self)

    # What people do

    def tag(self, text: str = f"<@{ME}> save this", *, event: str = "Ev1", user: str = "U0RIYA") -> None:
        mention = {"type": "app_mention", "user": user, "text": text, "ts": "1764763320.000300", "channel": CHANNEL}
        mention["thread_ts"] = THREAD
        self.envelopes.put_nowait(
            {
                "envelope_id": f"env-{event}-{len(self.acks)}-{self.envelopes.qsize()}",
                "type": "events_api",
                "payload": {"event_id": event, "event": mention},
            }
        )

    def press(self, action: str, draft: str, *, user: str = "U0KABIR", ts: str = "") -> None:
        payload = {
            "type": "block_actions",
            "user": {"id": user},
            "container": {"channel_id": CHANNEL, "message_ts": ts or self.posted[-1]},
            "actions": [{"action_id": action, "value": draft}],
        }
        envelope = f"env-press-{action}-{len(self.acks)}-{self.envelopes.qsize()}"
        self.envelopes.put_nowait({"envelope_id": envelope, "type": "interactive", "payload": payload})

    # What it shows

    @property
    def last(self) -> tuple[str, list[dict[str, Any]]]:
        return self.shown[self.posted[-1]]

    @property
    def text(self) -> str:
        """All the text of the agent's last message, as Slack gets it."""
        return json.dumps(self.last[1], ensure_ascii=False)

    @property
    def buttons(self) -> dict[str, str]:
        """The buttons of the last message: the draft of each, by its action."""
        return {
            one["action_id"]: one["value"]
            for block in self.last[1]
            if block["type"] == "actions"
            for one in block["elements"]
        }

    def called(self, method: str) -> list[dict[str, Any]]:
        return [values for name, values in self.calls if name == method]


class Room:
    """The hub and the Slack part, running."""

    def __init__(self, slack: Slack, claude: Claude, store: Store) -> None:
        self.slack = slack
        self.claude = claude
        self.store = store
        self.bus = Bus()
        self.heard = self.bus.subscribe(Pattern)
        self.engine = Engine(self.bus, store, HUB)
        http = httpx2.AsyncClient(transport=httpx2.MockTransport(slack.handle))
        self.messages: list[Pattern] = []
        self.running = [
            asyncio.create_task(self._collect()),
            asyncio.create_task(self.engine.run()),
            asyncio.create_task(
                part.run(self.bus, claude.claude, http=http, connect=slack.connect, pauses=(0.01, 0.02, 0.04))
            ),
        ]

    async def stop(self) -> None:
        """Stop it as the program stops, and let go of the data folder."""
        for task in self.running:
            task.cancel()
        await asyncio.gather(*self.running, return_exceptions=True)
        self.store.close()

    async def _collect(self) -> None:
        async for message in self.heard:
            self.messages.append(message)

    async def until(self, right: Callable[[], object]) -> None:
        async with asyncio.timeout(10):
            while not right():  # noqa: ASYNC110, the made-up Slack can only be asked again and again
                await asyncio.sleep(0.005)

    async def quiet(self) -> None:
        for _ in range(5):
            await asyncio.sleep(0.01)

    @property
    def records(self) -> dict[str, DecisionRecord]:
        return self.store.records()

    def health(self) -> list[ServiceHealth]:
        return [one for one in self.messages if isinstance(one, ServiceHealth) and one.name == "slack"]

    def written(self) -> list[RecordWritten]:
        return [one for one in self.messages if isinstance(one, RecordWritten)]

    async def tagged(self, text: str = f"<@{ME}> save this", **values: Any) -> dict[str, str]:
        """Tag the agent, and wait for its buttons."""
        before = len(self.slack.posted)
        self.slack.tag(text, **values)
        await self.until(lambda: len(self.slack.posted) > before and "Reading" not in self.slack.last[0])
        return self.slack.buttons


@pytest.fixture(autouse=True)
def nothing_of_this_computer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """None of this computer's settings or tokens: the real `agent/.env` is never read."""
    for name in os.environ:
        if name.startswith("BUILDBERRY_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("BUILDBERRY_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("BUILDBERRY_HEARING_SERVICE", "off")
    monkeypatch.setenv("BUILDBERRY_SHEET_URL", "")
    monkeypatch.setenv("BUILDBERRY_CLAUDE_KEY", "made-up")
    monkeypatch.setenv("BUILDBERRY_SLACK_ADDRESS", ADDRESS)
    env = tmp_path / ".env"
    env.write_text(f"BUILDBERRY_SLACK_APP_TOKEN={APP_TOKEN}\nBUILDBERRY_SLACK_BOT_TOKEN={BOT_TOKEN}\n")
    monkeypatch.setattr(web, "ENV_FILE", env)


type OpenRoom = Callable[[], Room]


@pytest.fixture
def slack() -> Slack:
    return Slack()


@pytest.fixture
def claude() -> Claude:
    return Claude()


@pytest.fixture
async def open_room(slack: Slack, claude: Claude) -> AsyncIterator[OpenRoom]:
    """Starts the program, always with the same data folder."""
    opened: list[Room] = []

    def open_one() -> Room:
        opened.append(Room(slack, claude, Store()))
        return opened[-1]

    yield open_one
    for room in opened:
        await room.stop()


@pytest.fixture
async def room(open_room: OpenRoom) -> Room:
    room = open_room()
    await room.until(lambda: room.slack.opened > 0)
    return room
