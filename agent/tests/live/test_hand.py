"""What tells the add-on in the agent's browser about the hand, with a made-up program on one side of it.

The add-on's own tests are in `meet-helper/`. `test_meet_hand.py` has all of it in the real room.
"""

import asyncio
import base64
import json
import os
import struct
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from websockets.asyncio.server import Server, ServerConnection, serve

from buildberry.places import AGENT, REPO
from buildberry.sound.room import HandStatus

from .conftest import free_port

HAND = REPO / "deploy" / "meet" / "room" / "hand.py"
IN_CALL = {"mode": "meet", "length": None}


class Program:
    """Shows one page the hand, as `/api/live` does."""

    def __init__(self) -> None:
        self.port = free_port()
        self.snapshot: dict[str, Any] = {"type": "snapshot", "meeting": IN_CALL, "hand": None}
        self._server: Server | None = None
        self._pages: set[ServerConnection] = set()

    async def start(self) -> None:
        self._server = await serve(self._live, "127.0.0.1", self.port)

    async def stop(self) -> None:
        if self._server:
            self._server.close()
            await self._server.wait_closed()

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

    def __init__(self, process: asyncio.subprocess.Process, status: Path) -> None:
        self._process = process
        self._status = status

    async def hears(self, seconds: float = 10) -> bool:
        assert self._process.stdout
        async with asyncio.timeout(seconds):
            (length,) = struct.unpack("=I", await self._process.stdout.readexactly(4))
            up = json.loads(await self._process.stdout.readexactly(length))["up"]
            assert isinstance(up, bool)
            return up

    async def hears_nothing(self) -> None:
        with pytest.raises(TimeoutError):
            await self.hears(1)

    def say(self, **now: bool) -> None:
        assert self._process.stdin
        message = json.dumps(now).encode()
        self._process.stdin.write(struct.pack("=I", len(message)) + message)

    def _has_written(self, status: HandStatus) -> bool:
        return self._status.exists() and HandStatus.model_validate_json(self._status.read_bytes()) == status

    async def until_written(self, status: HandStatus) -> None:
        async with asyncio.timeout(5):
            while not self._has_written(status):  # noqa: ASYNC110
                await asyncio.sleep(0.05)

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
    yield AddOn(process, tmp_path / "hand.json")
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


async def test_it_writes_down_what_the_add_on_says_and_ends_with_it(add_on: AddOn) -> None:
    await add_on.until_written(HandStatus(button=False, works=True))
    add_on.say(button=True, works=False)
    await add_on.until_written(HandStatus(button=True, works=False))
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
    yield AddOn(process, tmp_path / "hand.json")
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
    room_add_on.say(button=True, works=True)
    await room_add_on.until_written(HandStatus(button=True, works=True))
    say_raw(room_add_on, {"sharing": False})
    await posts.until(1)
    assert [one[0] for one in posts.got] == ["/api/screens/stopped"]


async def test_a_program_that_isnt_there_disturbs_nothing(room_add_on: AddOn, posts: Posts) -> None:
    await posts.stop()
    say_raw(room_add_on, {"sharing": True})
    room_add_on.say(button=True, works=False)
    await room_add_on.until_written(HandStatus(button=True, works=False))
    assert await room_add_on.close() == 0
