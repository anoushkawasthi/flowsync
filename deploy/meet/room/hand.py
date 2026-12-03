#!/opt/python/bin/python3
"""Tells the add-on in the agent's browser whether the program's hand is up and which call the program wants it in.

It also writes down what the add-on says about both. Chrome starts it, and only the add-on can talk to it: over its
input and output, where each message is JSON behind its length in four bytes. `meet-helper/` has the add-on.
"""

import asyncio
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

from pydantic import BaseModel, ValidationError
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from buildberry.contracts.call import CallState
from buildberry.sound.room import CallStatus, HandStatus, write

RETRY_SECONDS = 0.5
AWAY_SECONDS = 5.0
"""After this long without the program, nobody could call on its hand, so it's taken down. No call is wanted either."""
STATUS_SECONDS = 1.0
CALL_SECONDS = 0.5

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


def wanted(state: bytes) -> Wish | None:
    """The call that the agent is on its way into, from what the program says at `/api/call`."""
    way = CallState.model_validate_json(state).way
    return {"request": way.request, "call": way.call} if way and way.state != "problem" else None


async def ask(program: str, say: Callable[[Wish | None], None]) -> None:
    """Say which call the program wants, again and again, until it's cancelled."""
    address = program.rstrip("/") + "/api/call"
    http = build_opener(ProxyHandler({}))

    def read() -> bytes:
        with http.open(address, timeout=AWAY_SECONDS) as answer:
            body: bytes = answer.read()
            return body

    there = time.monotonic()
    while True:
        try:
            say(wanted(await asyncio.to_thread(read)))
            there = time.monotonic()
        except (OSError, ValidationError):
            if time.monotonic() - there > AWAY_SECONDS:
                say(None)
        await asyncio.sleep(CALL_SECONDS)


class AddOn:
    """The add-on at the other end. It's told everything again when one thing has changed."""

    def __init__(self) -> None:
        self._up: bool | None = None
        self._call: Wish | None = None

    def hand(self, up: bool) -> None:
        self._up = up
        self._send()

    def call(self, wish: Wish | None) -> None:
        if wish != self._call:
            self._call = wish
            self._send()

    def _send(self) -> None:
        if self._up is None:  # nothing has come from the program yet
            return
        message = json.dumps({"up": self._up, "call": self._call}).encode()
        sys.stdout.buffer.write(struct.pack("=I", len(message)) + message)
        sys.stdout.buffer.flush()


class Said(HandStatus):
    call: CallStatus


async def listen(hand_file: Path, call_file: Path) -> None:
    """Write down what the add-on said last, at once and then every second. It ends when Chrome closes the line."""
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
                with suppress(ValidationError):
                    now = Said.model_validate_json(message)
                    said[hand_file], said[call_file] = HandStatus(button=now.button, works=now.works), now.call
                    write_down()
    finally:
        writing.cancel()


async def main() -> None:
    run, program, add_on = Path(os.environ["XDG_RUNTIME_DIR"]), os.environ["ROOM_PROGRAM"], AddOn()
    listening = asyncio.create_task(listen(run / "hand.json", run / "call.json"))
    following = asyncio.create_task(follow(program, add_on.hand))
    asking = asyncio.create_task(ask(program, add_on.call))
    done, rest = await asyncio.wait((listening, following, asking), return_when=asyncio.FIRST_COMPLETED)
    for task in rest:
        task.cancel()
    for task in done:
        task.result()


if __name__ == "__main__":
    asyncio.run(main())
