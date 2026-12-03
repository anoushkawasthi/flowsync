#!/opt/python/bin/python3
"""Tells the add-on in the agent's browser whether the program's hand is up, writes down what the add-on says about the
hand, and posts its pictures of a shared screen to the program.

Chrome starts it while a page of Google Meet is open, and only the add-on can talk to it: over its input and output,
where each message is JSON behind its length in four bytes. `meet-helper/` has the add-on.

The add-on says `{"button": ..., "works": ...}` about the hand. About a shared screen, it says `{"screen": <base64>,
"type": "image/webp"}` when the screen has changed, `{"sharing": true}` when it's still the same, and
`{"sharing": false}` when nobody shares one any more. Those go to `/api/screens`, with the room's password, so the
program knows they're from the room.
"""

import asyncio
import base64
import binascii
import json
import os
import struct
import sys
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import Any

import aiohttp
from pydantic import ValidationError
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from buildberry.sound.room import HandStatus, write

RETRY_SECONDS = 0.5
AWAY_SECONDS = 5.0
"""After this long without the program, nobody could call on its hand, so it's taken down."""
STATUS_SECONDS = 1.0
POST_SECONDS = 5.0
MOST_WAITING = 3
"""Pictures that wait for the program beyond these are dropped. A newer one comes soon anyway."""
SCREEN_TYPES = ("image/jpeg", "image/webp")


class Board:
    """What the program says, as far as it's about the hand."""

    def __init__(self) -> None:
        self._in_call = False
        self._hand: str | None = None

    def up(self, message: dict[str, Any]) -> bool:
        """Is the hand up in a Google Meet call after this message?"""
        match message["type"]:
            case "snapshot":
                meeting = message["meeting"]
                self._in_call = meeting is not None and meeting["mode"] == "meet" and meeting["length"] is None
                self._hand = message["hand"] and message["hand"]["id"]
            case "hand_up":
                self._hand = message["hand"]["id"]
            case "hand_down" if message["hand"] == self._hand:
                self._hand = None
        return self._in_call and self._hand is not None


async def follow(program: str, say: Callable[[bool], None]) -> None:
    """Say how the hand is, at the start and whenever it changes, until it's cancelled."""
    address = program.rstrip("/").replace("http", "ws", 1) + "/api/live"
    loop = asyncio.get_running_loop()
    said: bool | None = None

    def tell(up: bool) -> None:
        nonlocal said
        if up != said:
            said = up
            say(up)

    away: asyncio.TimerHandle | None = None
    while True:
        away = away or loop.call_later(AWAY_SECONDS, tell, False)
        board = Board()
        with suppress(OSError, WebSocketException, TimeoutError):
            async with connect(address, max_size=None, proxy=None, ping_interval=5, ping_timeout=5) as socket:
                async for text in socket:
                    message = json.loads(text)
                    up = board.up(message)
                    if away and message["type"] == "snapshot":
                        away.cancel()
                        away = None
                    if away is None:
                        tell(up)
        await asyncio.sleep(RETRY_SECONDS)


def send(up: bool) -> None:
    message = json.dumps({"up": up}).encode()
    sys.stdout.buffer.write(struct.pack("=I", len(message)) + message)
    sys.stdout.buffer.flush()


def log(text: str) -> None:
    """One line for Chrome's log. A picture that fails never disturbs the meeting."""
    print(f"hand.py: {text}", file=sys.stderr, flush=True)


class Screens:
    """Posts what the add-on says about a shared screen, one at a time and in order."""

    def __init__(self, program: str, key_file: Path) -> None:
        self._program = program.rstrip("/")
        self._key_file = key_file
        self._waiting: asyncio.Queue[tuple[str, bytes, str | None]] = asyncio.Queue(MOST_WAITING)

    def take(self, message: dict[str, Any]) -> bool:
        """Queue it if it's about the screen. False if it's about something else."""
        if "screen" in message:
            kind = message.get("type")
            try:
                picture = base64.b64decode(message["screen"], validate=True)
            except (binascii.Error, TypeError, ValueError):
                picture = b""
            if kind not in SCREEN_TYPES or not picture:
                log("the add-on sent a picture that isn't one")
                return True
            self._queue("/api/screens", picture, kind)
        elif message.get("sharing") is True:
            self._queue("/api/screens/still", b"", None)
        elif message.get("sharing") is False:
            self._queue("/api/screens/stopped", b"", None)
        else:
            return False
        return True

    def _queue(self, path: str, body: bytes, kind: str | None) -> None:
        try:
            self._waiting.put_nowait((path, body, kind))
        except asyncio.QueueFull:
            log(f"the program is slow, so {path} was dropped")

    async def post(self) -> None:
        """Post until it's cancelled."""
        timeout = aiohttp.ClientTimeout(total=POST_SECONDS)
        async with aiohttp.ClientSession(timeout=timeout, trust_env=False) as session:
            while True:
                path, body, kind = await self._waiting.get()
                try:
                    key = self._key_file.read_text().strip()
                    headers = {"X-Room-Key": key} | ({"Content-Type": kind} if kind else {})
                    async with session.post(self._program + path, data=body or None, headers=headers) as answer:
                        if answer.status >= 300:
                            log(f"the program answered {path} with {answer.status}: {(await answer.text())[:200]}")
                except (OSError, aiohttp.ClientError, TimeoutError) as error:
                    log(f"{path} didn't reach the program: {error!r}")


async def listen(status_file: Path, screens: Screens) -> None:
    """Write down every second what the add-on said last about the hand, and hand on what's about the screen. It ends
    when Chrome closes the line."""
    status = HandStatus(button=False, works=True)

    async def keep_writing() -> None:
        while True:
            write(status_file, status)
            await asyncio.sleep(STATUS_SECONDS)

    reader = asyncio.StreamReader()
    await asyncio.get_running_loop().connect_read_pipe(lambda: asyncio.StreamReaderProtocol(reader), sys.stdin)
    writing = asyncio.create_task(keep_writing())
    try:
        with suppress(asyncio.IncompleteReadError):
            while True:
                (length,) = struct.unpack("=I", await reader.readexactly(4))
                message = await reader.readexactly(length)
                with suppress(ValueError):
                    said = json.loads(message)
                    if isinstance(said, dict) and screens.take(said):
                        continue
                with suppress(ValidationError):
                    status = HandStatus.model_validate_json(message)
    finally:
        writing.cancel()


async def main() -> None:
    program = os.environ["ROOM_PROGRAM"]
    screens = Screens(program, Path(os.environ.get("ROOM_PASSWORD_FILE", "/run/password")))
    listening = asyncio.create_task(listen(Path(os.environ["XDG_RUNTIME_DIR"]) / "hand.json", screens))
    following = asyncio.create_task(follow(program, send))
    posting = asyncio.create_task(screens.post())
    done, rest = await asyncio.wait((listening, following, posting), return_when=asyncio.FIRST_COMPLETED)
    for task in rest:
        task.cancel()
    for task in done:
        task.result()


if __name__ == "__main__":
    asyncio.run(main())
