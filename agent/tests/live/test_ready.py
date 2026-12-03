"""The ready check, with services that answer as the real ones do."""

import asyncio
from collections.abc import Iterable
from pathlib import Path

import httpx2
import pytest
from httpx2 import AsyncClient
from starlette.testclient import TestClient
from typer.testing import CliRunner

from buildberry.bus import Bus
from buildberry.claude.limit import counter
from buildberry.claude.options import ClaudeSettings
from buildberry.commands import ready as command
from buildberry.contracts.events import Money, ServerHealth, ServiceHealth
from buildberry.contracts.sound import MICROPHONE_BYTES, SoundHello, pack_piece
from buildberry.discover import Part
from buildberry.hub.engine import HubSettings
from buildberry.hub.server import make_app
from buildberry.settings import load
from buildberry.sound import part, ready
from buildberry.sound.ready import check, is_ready, tell_money, tell_room
from buildberry.sound.room import BridgeStatus, HandStatus, RoomStatus
from buildberry.sound.socket import Connection, SoundLine

GOOD = ServerHealth(load=0.2, free_memory_mb=9000, too_busy=False)
PAGE = "https://server.example.ts.net"


BRIDGE = BridgeStatus(program=True, meeting=False, sound=False, problem="")
HAND = HandStatus(button=True, works=True)
ROOM = RoomStatus(chrome=True, screen=True, bridge=BRIDGE, speaker=True, microphone=True, quiet_seconds=0, hand=HAND)


class Services:
    """Every web address the check asks. Each says yes to the made-up keys, unless the test says otherwise."""

    def __init__(self) -> None:
        self.status: dict[str, int] = {}
        self.room: RoomStatus | None = None
        self.asked: list[httpx2.Request] = []

    def answer(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/health":
            if self.room is None:
                raise httpx2.ConnectError("no room", request=request)
            return httpx2.Response(200 if self.room.works else 503, content=self.room.model_dump_json())
        self.asked.append(request)
        status = self.status.get(request.url.host, 400 if request.url.host == "api.sarvam.ai" else 200)
        if status == 0:
            raise httpx2.ConnectError("no internet", request=request)
        return httpx2.Response(status)

    def client(self) -> httpx2.AsyncClient:
        return AsyncClient(transport=httpx2.MockTransport(self.answer))


@pytest.fixture
def services(monkeypatch: pytest.MonkeyPatch) -> Services:
    monkeypatch.setenv("BUILDBERRY_HUB_PAGES", PAGE)
    return Services()


@pytest.fixture
async def bus() -> Bus:
    return Bus()


@pytest.fixture
async def line(bus: Bus) -> SoundLine:
    line = SoundLine(bus)
    line.on = True
    return line


def speak(line: SoundLine, samples: bytes) -> None:
    connection = Connection()
    line.read(connection, SoundHello(stream="a", source="page", page="page-a").model_dump_json(), None)
    line.read(connection, None, pack_piece(0, samples))


def down(checks: Iterable[ServiceHealth]) -> dict[str, str]:
    return {one.name: one.note for one in checks if one.state == "down"}


async def test_all_is_well(services: Services, line: SoundLine) -> None:
    speak(line, b"\x00\x20" * (MICROPHONE_BYTES // 2))
    services.room = ROOM
    parts = [ServiceHealth(name=name, label=name, state="ok", note="") for name in ("claude", "hearing", "publish")]
    checks = await check(line, GOOD, parts, services.client())
    assert is_ready(checks)
    assert {one.state for one in checks} == {"ok"}
    assert [one.name for one in checks] == [
        *("microphone", "connection", "room", "call", "meet-hand", "address", "claude-key", "sarvam-key"),
        *("soniox-key", "hearing", "publish", "money", "claude", "load", "memory", "disk"),
    ]
    headers = {request.url.host: request.headers for request in services.asked}
    assert headers["api.anthropic.com"]["x-api-key"] == "made-up-claude-key"
    assert headers["api.sarvam.ai"]["api-subscription-key"] == "made-up-sarvam-key"
    assert headers["api.soniox.com"]["authorization"] == "Bearer made-up-soniox-key"
    assert "made-up" not in str(checks)


async def test_everything_that_is_wrong_is_named(services: Services, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUILDBERRY_HUB_PAGES", "")
    monkeypatch.setenv("BUILDBERRY_SOUND_LOW_DISK_MB", "1000000000")
    monkeypatch.setenv("BUILDBERRY_CLAUDE_LIMIT_BUILDING_USD", "0")
    services.status = {"api.anthropic.com": 401, "api.sarvam.ai": 403, "api.soniox.com": 0}
    busy = ServerHealth(load=9, free_memory_mb=100, too_busy=True)
    hearing = ServiceHealth(name="hearing", label="Hearing", state="down", note="It stopped.")
    wrong = down(await check(None, busy, [hearing], services.client()))
    assert list(wrong) == [
        *("program", "address", "claude-key", "sarvam-key", "soniox-key", "hearing", "money", "load", "memory", "disk"),
    ]
    assert all(wrong.values())
    assert "internet" in wrong["soniox-key"]
    assert "BUILDBERRY_CLAUDE_KEY" in wrong["claude-key"]


async def test_what_is_switched_off_doesnt_make_it_fail(
    services: Services, line: SoundLine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BUILDBERRY_SOUND_SWITCHED_OFF", "sarvam-key address")
    monkeypatch.setenv("BUILDBERRY_HUB_PAGES", "")
    services.status = {"api.sarvam.ai": 403}
    checks = await check(line, GOOD, (), services.client())
    assert is_ready(checks)
    off = {one.name for one in checks if one.state == "off"}
    assert off == {
        "microphone",
        "connection",
        "room",
        "call",
        "meet-hand",
        "hearing",
        "publish",
        "sarvam-key",
        "address",
    }
    assert "api.sarvam.ai" not in {request.url.host for request in services.asked}


async def test_a_missing_key(
    services: Services, line: SoundLine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("BUILDBERRY_SONIOX_KEY")
    monkeypatch.setattr("buildberry.settings.AGENT", tmp_path)
    wrong = down(await check(line, GOOD, (), services.client()))
    assert list(wrong) == ["soniox-key"]
    assert "Put BUILDBERRY_SONIOX_KEY=... in" in wrong["soniox-key"]


@pytest.mark.parametrize(("page", "status"), [(PAGE, 502), (PAGE, 403), (PAGE, 0), ("http://server.example", 200)])
async def test_an_address_that_doesnt_work(
    services: Services, line: SoundLine, monkeypatch: pytest.MonkeyPatch, page: str, status: int
) -> None:
    monkeypatch.setenv("BUILDBERRY_HUB_PAGES", page)
    services.status = {"server.example.ts.net": status}
    assert list(down(await check(line, GOOD, (), services.client()))) == ["address"]


async def test_a_microphone_that_brings_nothing(services: Services, bus: Bus) -> None:
    now = 100.0
    line = SoundLine(bus, lambda: now)
    line.on = True
    speak(line, bytes(MICROPHONE_BYTES))
    assert not down(await check(line, GOOD, (), services.client()))
    now += 0.5
    line._noise_at -= 11
    assert list(down(await check(line, GOOD, (), services.client()))) == ["microphone"]
    now += 5
    assert list(down(await check(line, GOOD, (), services.client()))) == ["connection"]


def with_bridge(**now: object) -> RoomStatus:
    return ROOM.model_copy(update={"bridge": BRIDGE.model_copy(update=now)})


def with_hand(**now: object) -> RoomStatus:
    return ROOM.model_copy(update={"hand": HAND.model_copy(update=now)})


@pytest.mark.parametrize(
    ("status", "name", "state", "says"),
    [
        (None, "room", "off", "buildberry room start"),
        (ROOM.model_copy(update={"chrome": False}), "room", "down", "its browser"),
        (ROOM.model_copy(update={"bridge": None}), "room", "down", "its sound"),
        (with_bridge(program=False), "room", "down", "can't reach"),
        (with_bridge(meeting=True, problem="Another page has the microphone."), "call", "down", "Another page"),
        (ROOM.model_copy(update={"speaker": False}), "call", "off", "with the call's link"),
        (with_bridge(meeting=True).model_copy(update={"speaker": False}), "call", "down", "join the call"),
        (with_bridge(meeting=True).model_copy(update={"microphone": False}), "call", "down", "allow the microphone"),
        (ROOM.model_copy(update={"quiet_seconds": 130}), "call", "slow", "speaker in Meet"),
        (ROOM.model_copy(update={"speaker": False, "hand": None}), "meet-hand", "off", ""),
        (ROOM.model_copy(update={"hand": None}), "meet-hand", "slow", "add-on for it doesn't run"),
        (with_hand(button=False), "meet-hand", "slow", "can't be found"),
        (with_hand(works=False), "meet-hand", "slow", "nothing changed"),
    ],
)
async def test_what_is_wrong_with_the_room(
    services: Services,
    line: SoundLine,
    status: RoomStatus | None,
    name: str,
    state: str,
    says: str,
) -> None:
    services.room = status
    before = [ServiceHealth(name=one, label=one, state="ok", note="from before") for one in ("room", "call")]
    checks = await check(line, GOOD, before, services.client())
    assert [one.name for one in checks].count(name) == 1
    found = {one.name: one for one in checks}
    assert found[name].state == state
    assert says in found[name].note
    assert is_ready(checks) == (state != "down")


async def test_a_call_may_be_quiet_for_longer_than_a_table(services: Services, line: SoundLine) -> None:
    services.room = ROOM
    connection = Connection()
    line.read(connection, SoundHello(stream="a", source="meet", page=None).model_dump_json(), None)
    line.read(connection, None, pack_piece(0, bytes(MICROPHONE_BYTES)))
    line._noise_at -= 60
    assert is_ready(await check(line, GOOD, (), services.client()))


async def test_the_room_is_published_when_it_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    services = Services()
    client = services.client()
    monkeypatch.setattr(ready, "ROOM_SECONDS", 0.01)
    monkeypatch.setattr(ready.httpx2, "AsyncClient", lambda timeout: client)
    bus = Bus()
    with bus.subscribe(ServiceHealth) as told:
        telling = asyncio.create_task(tell_room(bus))
        assert [((await anext(told)).name, "off") for _ in range(3)] == [
            ("room", "off"),
            ("call", "off"),
            ("meet-hand", "off"),
        ]
        services.room = ROOM
        assert [(one := await anext(told)).state for _ in range(3)] == ["ok", "ok", "ok"]
        assert one.name == "meet-hand"
        await asyncio.sleep(0.05)
        assert told._waiting.empty()
        telling.cancel()


async def test_the_money_left_is_published_when_it_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ready, "MONEY_SECONDS", 0.01)
    bus = Bus()
    with bus.subscribe(Money) as told:
        telling = asyncio.create_task(tell_money(bus))
        assert (await anext(told)).spent_usd == 0
        counting = counter(load("claude", ClaudeSettings))
        counting.reserve("notes", "claude-haiku-5-5", 1.5)
        assert (await anext(told)).spent_usd == 1.5
        await asyncio.sleep(0.05)
        assert told._waiting.empty()
        telling.cancel()


def test_a_page_and_the_command_read_the_same(monkeypatch: pytest.MonkeyPatch) -> None:
    clients = Services().client
    monkeypatch.setattr(ready.httpx2, "AsyncClient", lambda timeout: clients())
    # The sound part reads these for itself, and how busy this computer is must not count.
    monkeypatch.setenv("BUILDBERRY_HUB_BUSY_LOAD", "1000")
    monkeypatch.setenv("BUILDBERRY_HUB_BUSY_MEMORY_MB", "0")
    settings = HubSettings(port=8790, pages="", last_words_seconds=1, busy_load=1000, busy_memory_mb=0)
    app = make_app(settings, [Part("sound", part.run, part.FEATURES)])
    with TestClient(app, base_url="http://127.0.0.1:8790") as client:
        answer = client.get("/api/ready")
        with client.websocket_connect("ws://127.0.0.1:8790/api/live") as page:
            page.receive_json()
            for _ in range(5):
                if money := page.receive_json()["health"]["money"]:
                    break
    assert money[0]["use"] == "building"
    assert "address" in {one["name"] for one in answer.json() if one["state"] == "down"}

    import typer

    program = typer.Typer()
    program.command()(command.run)
    monkeypatch.setattr(command.httpx2, "get", lambda *_, **__: httpx2.Response(200, content=answer.content))
    done = CliRunner().invoke(program, [])
    assert done.exit_code == 1
    assert "WRONG    Address [address]" in done.output
    assert "Not ready: 1 thing is wrong." in done.output
