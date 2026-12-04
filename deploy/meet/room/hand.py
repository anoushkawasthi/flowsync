#!/opt/python/bin/python3
"""Tells the add-on in the agent's browser whether the program's hand is up and which call the program wants it in, and
posts the add-on's pictures of a shared screen to the program.

It also writes down what the add-on says about the hand and the call. Chrome starts it, and only the add-on can talk to
it: over its input and output, where each message is JSON behind its length in four bytes. `meet-helper/` has the
add-on.

About a shared screen, the add-on says `{"screen": <base64>, "type": "image/webp"}` when the screen has changed,
`{"sharing": true}` when it's still the same, and `{"sharing": false}` when nobody shares one any more. Those go to
`/api/screens`, with the room's password, so the program knows they're from the room.

When a meeting in a call has ended, it tells the add-on to leave that call. Only the agent's own tab leaves it: the call
goes on for everybody else.
"""

import asyncio
import base64
import binascii
import json
import os
import struct
import sys
import time
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import Any
from urllib.request import ProxyHandler, build_opener

import aiohttp
from pydantic import BaseModel, ValidationError
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from buildberry.contracts.call import CallState
from buildberry.sound.room import CallStatus, HandStatus, write

RETRY_SECONDS = 0.5
AWAY_SECONDS = 5.0
"""After this long without the program, nobody could call on its hand, so it's taken down. No call is wanted either."""
STATUS_SECONDS = 1.0
POST_SECONDS = 5.0
MOST_WAITING = 3
"""Pictures that wait for the program beyond these are dropped. A newer one comes soon anyway."""
SCREEN_TYPES = ("image/jpeg", "image/webp")
CALL_SECONDS = 0.5
LEAVE_SECONDS = 5.0
"""The agent leaves a call this long after its meeting has ended, so it can finish what it's saying."""

type Wish = dict[str, str]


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


def wanted(state: CallState) -> Wish | None:
    """The call that the agent is on its way into, from what the program says at `/api/call`."""
    way = state.way
    return {"request": way.request, "call": way.call} if way and way.state != "problem" else None


class Ended:
    """Notices that the meeting in a call has ended, from what the program says at `/api/call` again and again.

    Only a call that a meeting was on in is ever left, so a call that somebody joined by hand before any meeting began
    stays as it is. The program has to say that nothing is on and nothing is wanted for `LEAVE_SECONDS` without a break.
    An answer that didn't come starts them again, because the program may only be away for a moment. A new wish or a
    new meeting takes the leaving back.
    """

    def __init__(self, seconds: float = LEAVE_SECONDS) -> None:
        self._seconds = seconds
        self._call: str | None = None
        self._quiet: float | None = None
        self.leave: str | None = None

    def heard(self, state: CallState | None, now: float) -> str | None:
        """The call to leave after this answer, if there's one. None stands for an answer that didn't come."""
        if state is None:
            self._quiet = None
        elif state.on or state.way:
            self._quiet = self.leave = None
            if state.on:
                self._call = state.on.call
        else:
            self._quiet = now if self._quiet is None else self._quiet
            if self._call and now - self._quiet >= self._seconds:
                self.leave, self._call = self._call, None
        return self.leave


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


async def ask(program: str, say: Callable[[Wish | None], None], leave: Callable[[str | None], None]) -> None:
    """Say which call the program wants, and which one to leave, again and again, until it's cancelled."""
    address = program.rstrip("/") + "/api/call"
    http = build_opener(ProxyHandler({}))

    def read() -> bytes:
        with http.open(address, timeout=AWAY_SECONDS) as answer:
            body: bytes = answer.read()
            return body

    there, ended = time.monotonic(), Ended()
    while True:
        try:
            state: CallState | None = CallState.model_validate_json(await asyncio.to_thread(read))
        except (OSError, ValidationError):
            state = None
        # First, so that a new wish never reaches the add-on with the leaving that it takes back.
        leave(ended.heard(state, time.monotonic()))
        if state:
            there = time.monotonic()
            say(wanted(state))
        elif time.monotonic() - there > AWAY_SECONDS:
            say(None)
        await asyncio.sleep(CALL_SECONDS)


class AddOn:
    """The add-on at the other end. It's told everything again when one thing has changed."""

    def __init__(self) -> None:
        self._up: bool | None = None
        self._call: Wish | None = None
        self._leave: str | None = None

    def hand(self, up: bool) -> None:
        self._up = up
        self._send()

    def call(self, wish: Wish | None) -> None:
        if wish != self._call:
            self._call = wish
            self._send()

    def leave(self, call: str | None) -> None:
        if call != self._leave:
            self._leave = call
            self._send()

    def _send(self) -> None:
        if self._up is None:  # nothing has come from the program yet
            return
        leave = {"leave": self._leave} if self._leave else {}
        message = json.dumps({"up": self._up, "call": self._call} | leave).encode()
        sys.stdout.buffer.write(struct.pack("=I", len(message)) + message)
        sys.stdout.buffer.flush()


class Said(HandStatus):
    call: CallStatus


async def listen(hand_file: Path, call_file: Path, screens: Screens) -> None:
    """Write down what the add-on said last, at once and then every second, and hand on what's about the screen. It
    ends when Chrome closes the line."""
    said: dict[Path, BaseModel] = {hand_file: HandStatus(button=False, works=True), call_file: CallStatus()}

    def write_down() -> None:
        for file, status in said.items():
            write(file, status)

    async def keep_writing() -> None:
        while True:
            write_down()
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
                    parsed = json.loads(message)
                    if isinstance(parsed, dict) and screens.take(parsed):
                        continue
                with suppress(ValidationError):
                    now = Said.model_validate_json(message)
                    said[hand_file], said[call_file] = HandStatus(button=now.button, works=now.works), now.call
                    write_down()
    finally:
        writing.cancel()


async def main() -> None:
    run, program, add_on = Path(os.environ["XDG_RUNTIME_DIR"]), os.environ["ROOM_PROGRAM"], AddOn()
    screens = Screens(program, Path(os.environ.get("ROOM_PASSWORD_FILE", "/run/password")))
    listening = asyncio.create_task(listen(run / "hand.json", run / "call.json", screens))
    following = asyncio.create_task(follow(program, add_on.hand))
    asking = asyncio.create_task(ask(program, add_on.call, add_on.leave))
    posting = asyncio.create_task(screens.post())
    done, rest = await asyncio.wait((listening, following, asking, posting), return_when=asyncio.FIRST_COMPLETED)
    for task in rest:
        task.cancel()
    for task in done:
        task.result()


if __name__ == "__main__":
    asyncio.run(main())
