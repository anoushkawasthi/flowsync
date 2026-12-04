"""What tells the add-on in the agent's browser about the hand and the call, with a made-up program on one side of it.

The add-on's own tests are in `meet-helper/`. `test_meet_hand.py` has all of it in the real room.
"""

import asyncio
import base64
import importlib.util
import json
import os
import struct
import sys
from collections.abc import AsyncIterator
from http import HTTPStatus
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from aiohttp import web
from websockets.asyncio.server import Server, ServerConnection, serve
from websockets.datastructures import Headers
from websockets.http11 import Request, Response

from buildberry.contracts.call import CallMeeting, CallState, OnTheWay, WayState
from buildberry.places import AGENT, REPO
from buildberry.sound.room import CallStatus, HandStatus

from .conftest import free_port

HAND = REPO / "deploy" / "meet" / "room" / "hand.py"
IN_CALL = {"mode": "meet", "length": None}
CALL = "https://meet.google.com/abc-defg-hij"


def on_the_way(state: WayState, request: str = "one") -> CallState:
    problem = {"problem": "refused", "said": "The host said no.", "do": "Ask them."} if state == "problem" else {}
    way = {"request": request, "call": CALL, "state": state, "problem": None, "said": "", "do": ""} | problem
    return CallState(way=OnTheWay.model_validate(way), on=None)


IN_THE_MEETING = CallState(way=None, on=CallMeeting(meeting="meeting-one", call=CALL))
NOTHING = CallState(way=None, on=None)


class Program:
    """Shows one page the hand, as `/api/live` does, and says at `/api/call` which call it wants."""

    def __init__(self) -> None:
        self.port = free_port()
        self.snapshot: dict[str, Any] = {"type": "snapshot", "meeting": IN_CALL, "hand": None}
        self.call = CallState(way=None, on=None)
        self._server: Server | None = None
        self._pages: set[ServerConnection] = set()

    async def start(self) -> None:
        self._server = await serve(self._live, "127.0.0.1", self.port, process_request=self._state)

    async def stop(self) -> None:
        if self._server:
            self._server.close()
            await self._server.wait_closed()

    def _state(self, _: ServerConnection, request: Request) -> Response | None:
        if request.path != "/api/call":
            return None
        body = self.call.model_dump_json().encode()
        headers = Headers({"Content-Type": "application/json", "Content-Length": str(len(body)), "Connection": "close"})
        return Response(HTTPStatus.OK, "OK", headers, body)

    async def _live(self, page: ServerConnection) -> None:
        assert page.request and page.request.path == "/api/live"
        await page.send('{"type": "hello"}')
        await page.send(json.dumps(self.snapshot))
        self._pages.add(page)
        await page.wait_closed()
        self._pages.discard(page)

    async def say(self, **event: object) -> None:
        for page in self._pages:
            await page.send(json.dumps(event))


class AddOn:
    """The other end of it, as Chrome is."""

    def __init__(self, process: asyncio.subprocess.Process, run: Path) -> None:
        self._process = process
        self._run = run

    async def hears_all(self, seconds: float = 10) -> dict[str, Any]:
        assert self._process.stdout
        async with asyncio.timeout(seconds):
            (length,) = struct.unpack("=I", await self._process.stdout.readexactly(4))
            message: dict[str, Any] = json.loads(await self._process.stdout.readexactly(length))
            return message

    async def hears(self, seconds: float = 10) -> bool:
        up = (await self.hears_all(seconds))["up"]
        assert isinstance(up, bool)
        return up

    async def hears_nothing(self) -> None:
        with pytest.raises(TimeoutError):
            await self.hears(1)

    def say(self, call: CallStatus, **hand: bool) -> None:
        assert self._process.stdin
        message = json.dumps(hand | {"call": call.model_dump()}).encode()
        self._process.stdin.write(struct.pack("=I", len(message)) + message)

    async def until_written(self, *statuses: HandStatus | CallStatus) -> None:
        async with asyncio.timeout(5):
            while not all(self._has_written(status) for status in statuses):  # noqa: ASYNC110
                await asyncio.sleep(0.05)

    def _has_written(self, status: HandStatus | CallStatus) -> bool:
        file = self._run / ("hand.json" if isinstance(status, HandStatus) else "call.json")
        return file.exists() and type(status).model_validate_json(file.read_bytes()) == status

    async def close(self) -> int:
        assert self._process.stdin
        self._process.stdin.close()
        return await asyncio.wait_for(self._process.wait(), 5)


@pytest.fixture
async def program() -> AsyncIterator[Program]:
    program = Program()
    await program.start()
    yield program
    await program.stop()


@pytest.fixture
async def add_on(program: Program, tmp_path: Path) -> AsyncIterator[AddOn]:
    process = await asyncio.create_subprocess_exec(
        *(sys.executable, str(HAND), "chrome-extension://made-up/"),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        env=os.environ
        | {
            "ROOM_PROGRAM": f"http://127.0.0.1:{program.port}",
            "XDG_RUNTIME_DIR": str(tmp_path),
            "PYTHONPATH": str(AGENT / "src"),
        },
    )
    yield AddOn(process, tmp_path)
    if process.returncode is None:
        process.kill()
        await process.wait()


async def test_it_says_how_the_hand_is_and_each_change_once(program: Program, add_on: AddOn) -> None:
    assert await add_on.hears() is False
    await program.say(type="hand_up", hand={"id": "hand-1"})
    assert await add_on.hears() is True
    await program.say(type="hand_up", hand={"id": "hand-2"})
    await program.say(type="hand_down", hand="hand-1")
    await program.say(type="health")
    await add_on.hears_nothing()
    await program.say(type="hand_down", hand="hand-2")
    assert await add_on.hears() is False


async def test_only_in_a_google_meet_call(program: Program, add_on: AddOn) -> None:
    assert await add_on.hears() is False
    hand = {"id": "hand-1"}
    await program.say(type="snapshot", meeting={"mode": "table", "length": None}, hand=hand)
    await program.say(type="snapshot", meeting={"mode": "meet", "length": 60_000}, hand=hand)
    await program.say(type="snapshot", meeting=None, hand=None)
    await add_on.hears_nothing()
    await program.say(type="snapshot", meeting=IN_CALL, hand=hand)
    assert await add_on.hears() is True


async def test_the_hand_comes_down_when_the_program_stays_away(program: Program, add_on: AddOn) -> None:
    assert await add_on.hears() is False
    await program.say(type="hand_up", hand={"id": "hand-1"})
    assert await add_on.hears() is True
    program.snapshot["hand"] = {"id": "hand-1"}
    # A short gap changes nothing.
    await program.stop()
    await program.start()
    with pytest.raises(TimeoutError):
        await add_on.hears(6)
    await program.stop()
    assert await add_on.hears() is False
    await program.start()
    assert await add_on.hears() is True


async def test_it_passes_on_the_call_that_is_wanted_and_no_other(program: Program, add_on: AddOn) -> None:
    assert await add_on.hears_all() == {"up": False, "call": None}
    program.call = on_the_way("opening")
    wish = {"request": "one", "call": CALL}
    assert await add_on.hears_all() == {"up": False, "call": wish}
    program.call = on_the_way("asking")
    await add_on.hears_nothing()
    program.call = on_the_way("problem")
    assert await add_on.hears_all() == {"up": False, "call": None}
    program.call = on_the_way("opening", request="two")
    assert await add_on.hears_all() == {"up": False, "call": wish | {"request": "two"}}
    # The agent is in, and the meeting has started.
    program.call = IN_THE_MEETING
    assert await add_on.hears_all() == {"up": False, "call": None}


async def test_a_call_isnt_wanted_when_the_program_stays_away(program: Program, add_on: AddOn) -> None:
    program.call = on_the_way("asking")
    while (await add_on.hears_all())["call"] is None:
        pass
    await program.stop()
    assert (await add_on.hears_all())["call"] is None


async def test_a_link_that_isnt_a_call_is_never_passed_on(program: Program, add_on: AddOn) -> None:
    assert (await add_on.hears_all())["call"] is None
    way = on_the_way("opening").way
    assert way
    elsewhere = way.model_copy(update={"call": "https://example.com/abc-defg-hij"})
    program.call = CallState.model_construct(way=elsewhere, on=None)
    await add_on.hears_nothing()


async def test_it_writes_down_what_the_add_on_says_and_ends_with_it(add_on: AddOn) -> None:
    await add_on.until_written(HandStatus(button=False, works=True), CallStatus())
    call = CallStatus(joined=None, request="one", state="asking")
    add_on.say(call, button=True, works=False)
    await add_on.until_written(HandStatus(button=True, works=False), call)
    assert await add_on.close() == 0


class Posts:
    """Stands in for the program's `/api/screens`, and writes down what reaches it."""

    def __init__(self) -> None:
        self.port = free_port()
        self.got: list[tuple[str, str | None, str | None, str | None, bytes]] = []
        self._runner: web.AppRunner | None = None

    async def start(self) -> None:
        app = web.Application()
        app.router.add_post("/api/screens{rest:.*}", self._post)
        self._runner = web.AppRunner(app)
        await self._runner.setup()
        await web.TCPSite(self._runner, "127.0.0.1", self.port).start()

    async def stop(self) -> None:
        if self._runner:
            await self._runner.cleanup()

    async def _post(self, request: web.Request) -> web.Response:
        headers = request.headers
        self.got.append(
            (request.path, headers.get("X-Room-Key"), headers.get("Content-Type"), headers.get("Origin"),
             await request.read())
        )  # fmt: skip
        return web.Response(status=204)

    async def until(self, count: int) -> None:
        async with asyncio.timeout(5):
            while len(self.got) < count:  # noqa: ASYNC110
                await asyncio.sleep(0.05)


@pytest.fixture
async def posts() -> AsyncIterator[Posts]:
    posts = Posts()
    await posts.start()
    yield posts
    await posts.stop()


@pytest.fixture
async def room_add_on(posts: Posts, tmp_path: Path) -> AsyncIterator[AddOn]:
    (tmp_path / "password").write_text("made-up-password\n")
    process = await asyncio.create_subprocess_exec(
        *(sys.executable, str(HAND), "chrome-extension://made-up/"),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=os.environ
        | {
            "ROOM_PROGRAM": f"http://127.0.0.1:{posts.port}",
            "ROOM_PASSWORD_FILE": str(tmp_path / "password"),
            "XDG_RUNTIME_DIR": str(tmp_path),
            "PYTHONPATH": str(AGENT / "src"),
        },
    )
    yield AddOn(process, tmp_path)
    if process.returncode is None:
        process.kill()
        await process.wait()


def say_raw(add_on: AddOn, message: dict[str, Any]) -> None:
    assert add_on._process.stdin
    data = json.dumps(message).encode()
    add_on._process.stdin.write(struct.pack("=I", len(data)) + data)


async def test_it_posts_the_screen_with_the_rooms_key_and_no_origin(posts: Posts, room_add_on: AddOn) -> None:
    picture = b"RIFF made up, the program checks it"
    say_raw(room_add_on, {"screen": base64.b64encode(picture).decode(), "type": "image/webp"})
    say_raw(room_add_on, {"sharing": True})
    say_raw(room_add_on, {"sharing": False})
    await posts.until(3)
    assert posts.got[0] == ("/api/screens", "made-up-password", "image/webp", None, picture)
    assert [(path, key, origin, body) for path, key, _, origin, body in posts.got[1:]] == [
        ("/api/screens/still", "made-up-password", None, b""),
        ("/api/screens/stopped", "made-up-password", None, b""),
    ]


async def test_what_isnt_a_picture_goes_nowhere_and_the_hand_still_works(posts: Posts, room_add_on: AddOn) -> None:
    say_raw(room_add_on, {"screen": "not base64!", "type": "image/webp"})
    say_raw(room_add_on, {"screen": base64.b64encode(b"x").decode(), "type": "text/html"})
    room_add_on.say(CallStatus(), button=True, works=True)
    await room_add_on.until_written(HandStatus(button=True, works=True))
    say_raw(room_add_on, {"sharing": False})
    await posts.until(1)
    assert [one[0] for one in posts.got] == ["/api/screens/stopped"]


async def test_a_program_that_isnt_there_disturbs_nothing(room_add_on: AddOn, posts: Posts) -> None:
    await posts.stop()
    say_raw(room_add_on, {"sharing": True})
    room_add_on.say(CallStatus(), button=True, works=False)
    await room_add_on.until_written(HandStatus(button=True, works=False))
    assert await room_add_on.close() == 0


async def test_it_says_to_leave_the_call_when_its_meeting_has_ended(program: Program, add_on: AddOn) -> None:
    program.call = IN_THE_MEETING
    assert await add_on.hears_all() == {"up": False, "call": None}
    program.call = NOTHING
    # The agent can finish what it's saying first.
    with pytest.raises(TimeoutError):
        await add_on.hears_all(4)
    assert await add_on.hears_all() == {"up": False, "call": None, "leave": CALL}
    # It's said with the rest from now on, and a new wish takes it back.
    await program.say(type="hand_up", hand={"id": "hand-1"})
    assert await add_on.hears_all() == {"up": True, "call": None, "leave": CALL}
    program.call = on_the_way("opening")
    # Taken back first, so the add-on never has the wish and the leaving together.
    assert await add_on.hears_all() == {"up": True, "call": None}
    assert await add_on.hears_all() == {"up": True, "call": {"request": "one", "call": CALL}}


@pytest.fixture
def hand() -> ModuleType:
    spec = importlib.util.spec_from_file_location("room_hand", HAND)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def heard(hand: ModuleType, *answers: tuple[float, CallState | None]) -> list[str | None]:
    """What `Ended` says after each answer, at the second it came."""
    ended = hand.Ended()
    return [ended.heard(state, at) for at, state in answers]


def test_it_leaves_five_seconds_after_the_meeting_has_ended(hand: ModuleType) -> None:
    said = heard(hand, (0, IN_THE_MEETING), (10, NOTHING), (14.9, NOTHING), (15, NOTHING), (16, NOTHING))
    assert said == [None, None, None, CALL, CALL]


def test_an_answer_that_didnt_come_starts_the_seconds_again(hand: ModuleType) -> None:
    said = heard(hand, (0, IN_THE_MEETING), (1, NOTHING), (4, None), (5, NOTHING), (9.9, NOTHING), (10, NOTHING))
    assert said == [None, None, None, None, None, CALL]


def test_it_stays_while_the_meeting_is_on_after_a_restart(hand: ModuleType) -> None:
    # The program is started again, says for a moment that nothing is on, and then the meeting again.
    said = heard(hand, (0, IN_THE_MEETING), (1, None), (2, NOTHING), (4, IN_THE_MEETING), (8, NOTHING), (10, NOTHING))
    assert said == [None] * 6


def test_it_stays_when_its_called_into_the_same_call_again(hand: ModuleType) -> None:
    again = on_the_way("opening", request="two")
    said = heard(hand, (0, IN_THE_MEETING), (1, NOTHING), (4, again), (7, again), (8, IN_THE_MEETING), (12, NOTHING))
    assert said == [None] * 6


def test_a_call_joined_by_hand_before_any_meeting_is_left_alone(hand: ModuleType) -> None:
    # A meeting that was started without a link has no call that the program knows.
    assert heard(hand, (0, NOTHING), (60, NOTHING), (600, NOTHING)) == [None, None, None]


def test_it_leaves_only_once_and_a_new_wish_takes_it_back(hand: ModuleType) -> None:
    said = heard(
        hand, (0, IN_THE_MEETING), (1, NOTHING), (6, NOTHING), (7, on_the_way("opening")), (8, NOTHING), (20, NOTHING)
    )
    assert said == [None, None, CALL, None, None, None]
