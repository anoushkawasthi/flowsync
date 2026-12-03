#!/opt/python/bin/python3
"""Tells the add-on in the agent's browser whether the program's hand is up, and writes down what the add-on says.

Chrome starts it while a page of Google Meet is open, and only the add-on can talk to it: over its input and output,
where each message is JSON behind its length in four bytes. `meet-helper/` has the add-on.
"""

import asyncio
import json
import os
import struct
import sys
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from buildberry.sound.room import HandStatus, write

RETRY_SECONDS = 0.5
AWAY_SECONDS = 5.0
"""After this long without the program, nobody could call on its hand, so it's taken down."""
STATUS_SECONDS = 1.0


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


async def listen(status_file: Path) -> None:
    """Write down every second what the add-on said last. It ends when Chrome closes the line."""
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
                with suppress(ValidationError):
                    status = HandStatus.model_validate_json(message)
    finally:
        writing.cancel()


async def main() -> None:
    listening = asyncio.create_task(listen(Path(os.environ["XDG_RUNTIME_DIR"]) / "hand.json"))
    following = asyncio.create_task(follow(os.environ["ROOM_PROGRAM"], send))
    done, rest = await asyncio.wait((listening, following), return_when=asyncio.FIRST_COMPLETED)
    for task in rest:
        task.cancel()
    for task in done:
        task.result()


if __name__ == "__main__":
    asyncio.run(main())
