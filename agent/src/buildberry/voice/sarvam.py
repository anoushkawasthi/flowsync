"""Speaks with Sarvam. Its documents: https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/streaming-api/web-socket

Its sound is already what the speaker takes: one channel, 24,000 samples a second, 16 bits each. One connection is kept
open for the whole meeting, so an answer doesn't wait for a new one. Sarvam can't be told to stop in the middle, so
whoever stops it gets a new connection for the next text.
"""

import asyncio
import base64
import json
import logging
from collections.abc import AsyncGenerator, Callable
from contextlib import suppress
from typing import Any, Literal
from urllib.parse import urlencode

from pydantic import SecretStr
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, InvalidHandshake
from websockets.protocol import State

from ..contracts.events import ServiceHealth
from ..contracts.sound import VOICE_RATE

log = logging.getLogger(__name__)

ADDRESS = "wss://api.sarvam.ai/text-to-speech/ws"
MODEL = "bulbul:v4-flash"
RUPEES_FOR_1000_LETTERS = 2.0
"""Without tax. From https://docs.sarvam.ai/api/getting-started/pricing, checked on 2026-12-02."""

OPEN_SECONDS = 3.0
LATE_SECONDS = 0.8
"""Usually the first sound is there after 0.2 seconds. If not by now, a second connection is asked as well."""
ANSWER_SECONDS = 7.0
"""How long it may take until the next sound comes. Sarvam sometimes stands still for some seconds and then goes on."""
PING_SECONDS = 20.0
"""Sarvam ends a connection after 60 seconds without a message."""
TRIES = 2

_LOST = (ConnectionClosed, InvalidHandshake, OSError, TimeoutError, ValueError, KeyError)

type Tell = Callable[[ServiceHealth], None]


class NoVoice(Exception):
    """The text couldn't be spoken, or not to its end. The message says why."""


class Sarvam:
    """Makes the sound of one text after another. Two at once have a connection each."""

    def __init__(
        self, key: SecretStr, speaker: str, pace: float, temperature: float, tell: Tell, address: str = ADDRESS
    ) -> None:
        self._key = key
        self._voice = {
            "language_code": "hi-IN",
            "speaker": speaker,
            "pace": pace,
            "temperature": temperature,
            "speech_sample_rate": VOICE_RATE,
            "output_audio_codec": "linear16",
        }
        self._address = f"{address}?{urlencode({'model': MODEL, 'send_completion_event': 'true'})}"
        self._tell = tell
        self._told: Literal["ok", "down"] | None = None
        self._next: asyncio.Task[ClientConnection] | None = None
        """The connection for the next text."""
        self._closing: set[asyncio.Task[None]] = set()

    async def stay_ready(self) -> None:
        """Keep a connection open, until it's cancelled."""
        try:
            while True:
                self._get_ready()
                await asyncio.sleep(PING_SECONDS)
                if self._next and self._next.done() and not self._next.exception():
                    with suppress(ConnectionClosed):
                        await self._next.result().send(json.dumps({"type": "ping"}))
        finally:
            waiting, self._next = self._next, None
            if waiting:
                await _close(waiting)

    async def say(self, text: str) -> AsyncGenerator[bytes]:
        """The sound of a text, while it's made. It raises `NoVoice` if it can't be made to the end."""
        tries: dict[asyncio.Task[bytes], asyncio.Task[ClientConnection]] = {}
        whole: asyncio.Task[ClientConnection] | None = None
        try:
            first = await self._first_to_speak(text, tries)
            sound, connection = first.result(), tries[first]
            while sound:
                yield sound
                sound = await _next_sound(connection.result())
            whole = connection
            self._say_how("ok", "")
        except _LOST as problem:
            log.warning("Sarvam can't speak: %s", _why(problem))
            self._say_how("down", "Sarvam can't speak now, so answers are only written. It's tried again.")
            raise NoVoice(_why(problem)) from problem
        finally:
            for begun, connection in tries.items():
                begun.cancel()
                if connection is whole and self._next is None:
                    self._next = connection
                    continue
                closing = asyncio.create_task(_close(connection))
                self._closing.add(closing)
                closing.add_done_callback(self._closing.discard)
            self._get_ready()

    async def _first_to_speak(
        self, text: str, tries: dict[asyncio.Task[bytes], asyncio.Task[ClientConnection]]
    ) -> asyncio.Task[bytes]:
        """The try whose sound comes first. The next one starts when the one before is lost or late."""
        while True:
            if len(tries) < TRIES:
                self._get_ready()
                assert self._next
                connection, self._next = self._next, None
                tries[asyncio.create_task(_begin(connection, text))] = connection
            late = LATE_SECONDS if len(tries) < TRIES else None
            running = [begun for begun in tries if not begun.done()]
            done, _ = await asyncio.wait(running, timeout=late, return_when=asyncio.FIRST_COMPLETED)
            problems = {begun: begun.exception() for begun in done}
            for begun, problem in problems.items():
                if problem is None:
                    return begun
            for problem in filter(None, problems.values()):
                if len(tries) == TRIES and all(begun.done() for begun in tries):
                    raise problem
                log.warning("Sarvam can't speak, so it's asked again: %s", _why(problem))

    def _get_ready(self) -> None:
        now = self._next
        if now and now.done() and (now.cancelled() or now.exception() or now.result().state is not State.OPEN):
            now = None
        if now is None:
            self._next = asyncio.create_task(self._open())

    async def _open(self) -> ClientConnection:
        socket = await connect(
            self._address,
            additional_headers={"api-subscription-key": self._key.get_secret_value()},
            open_timeout=OPEN_SECONDS,
            close_timeout=1,
            max_size=None,
        )
        await socket.send(json.dumps({"type": "config", "data": self._voice}))
        return socket

    def _say_how(self, state: Literal["ok", "down"], note: str) -> None:
        if state != self._told:
            self._told = state
            self._tell(ServiceHealth(name="voice", label="Voice", state=state, note=note))


async def _begin(connection: asyncio.Task[ClientConnection], text: str) -> bytes:
    """Ask for a text, and wait for its first sound."""
    socket = await connection
    await socket.send(json.dumps({"type": "text", "data": {"text": text}}))
    await socket.send(json.dumps({"type": "flush"}))
    return await _next_sound(socket)


async def _next_sound(socket: ClientConnection) -> bytes:
    return _sound_in(await asyncio.wait_for(socket.recv(), ANSWER_SECONDS))


def _why(problem: BaseException) -> str:
    return str(problem) or type(problem).__name__


def _sound_in(message: str | bytes) -> bytes:
    """The sound in one message. It's empty in the last one."""
    answer: dict[str, Any] = json.loads(message)
    match answer["type"]:
        case "audio":
            return base64.b64decode(answer["data"]["audio"])
        case "event":
            return b""
    raise ValueError(answer["data"]["message"])


async def _close(opened: asyncio.Task[ClientConnection]) -> None:
    opened.cancel()
    with suppress(asyncio.CancelledError, *_LOST):
        await (await opened).close()
