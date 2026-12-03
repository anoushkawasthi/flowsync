"""The small program beside the agent's browser. In a Google Meet call it's the meeting's microphone and speaker.

It does what a page at the table does, over the same connection, and `contracts/sound.py` says what that is. What people
in the call say comes out of the browser's speaker, and the bridge sends it to the program. What the program says goes
into the browser's microphone. Nobody has to switch it on: it follows the board, and takes part in every meeting whose
mode is `meet`.

**When it's started again in the middle of a meeting** it goes on as the same microphone. A piece's number is the time
since the microphone was opened, and that moment is kept in a file. So the sound that was lost leaves a hole in the
numbers, and the program marks the gap.
"""

import asyncio
import json
import logging
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel, TypeAdapter, ValidationError
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import WebSocketException

from ..contracts.sound import (
    KEEP_MS,
    PIECE_MS,
    VOICE_BYTES,
    Play,
    Played,
    PlaySent,
    SoundAck,
    SoundClosed,
    SoundFromProgram,
    SoundHello,
    StopPlaying,
    pack_piece,
    unpack_piece,
)
from .mouth import Mouth, Speaker
from .pulse import DeviceError
from .room import BridgeStatus, write

log = logging.getLogger(__name__)

RETRY_SECONDS = 0.5
REFUSED_SECONDS = 5.0
"""After this long it asks again for a microphone that a page has. It only takes it over when the meeting begins."""
SILENT_SECONDS = 3.0
"""The program says something four times a second, so after this long without a word the line is dead."""
STATUS_SECONDS = 1.0

_FROM_PROGRAM: TypeAdapter[Any] = TypeAdapter(SoundFromProgram)

BOOT = Path("/proc/sys/kernel/random/boot_id")


class Ears(Protocol):
    """A device that sound comes from."""

    def read(self) -> bytes:
        """The next piece. Waits for it."""

    def close(self) -> None: ...


class Stream(BaseModel):
    """One opening of the microphone, as it's kept in the file."""

    meeting: str
    stream: str
    began: float
    """By the computer's clock since it was switched on, which no other clock can change."""
    boot: str

    @classmethod
    def new(cls, meeting: str) -> "Stream":
        return cls(meeting=meeting, stream=uuid.uuid4().hex, began=_now(), boot=_boot())

    def due(self) -> int:
        """The number of the piece that ends now."""
        return max(int((_now() - self.began) * 1000) // PIECE_MS - 1, 0)


def _now() -> float:
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def _boot() -> str:
    return BOOT.read_text().strip()


async def _next(socket: ClientConnection) -> str | bytes:
    async with asyncio.timeout(SILENT_SECONDS):
        return await socket.recv()


class Bridge:
    def __init__(
        self,
        program: str,
        open_ears: Callable[[], Ears],
        open_speaker: Callable[[], Speaker],
        stream_file: Path,
        status_file: Path | None = None,
    ) -> None:
        """`program` is the address of the program's pages, such as `http://127.0.0.1:8790`."""
        self._address = program.rstrip("/").replace("http", "ws", 1)
        self._open_ears = open_ears
        self._open_speaker = open_speaker
        self._stream_file = stream_file
        self._status_file = status_file
        self._meeting: str | None = None
        """The Meet call that's on, going by the board."""
        self._over: str | None = None
        """The last meeting whose microphone the program closed. The board may still show it for a moment."""
        self._changed = asyncio.Event()
        self._kept: deque[tuple[int, bytes]] = deque(maxlen=KEEP_MS // PIECE_MS)
        """What the program hasn't confirmed."""
        self._more = asyncio.Event()
        self._played: asyncio.Queue[Played] = asyncio.Queue()
        self._status = BridgeStatus(program=False, meeting=False, sound=False, problem="")

    async def run(self) -> None:
        """Take part in every call, until it's cancelled."""
        async with asyncio.TaskGroup() as group:
            group.create_task(self._follow_the_board())
            group.create_task(self._tell_status())
            while True:
                while self._meeting is None or self._meeting == self._over:
                    self._changed.clear()
                    await self._changed.wait()
                await self._take_part(self._meeting)

    def _connect(self, path: str) -> connect:
        address = f"{self._address}/api/{path}"
        return connect(address, max_size=None, proxy=None, ping_interval=5, ping_timeout=5, close_timeout=1)

    async def _follow_the_board(self) -> None:
        """Know which meeting is on. While the program is away, that's the last one it showed."""
        while True:
            with suppress(OSError, WebSocketException, TimeoutError):
                async with self._connect("live") as socket:
                    self._say(program=True)
                    async for text in socket:
                        message = json.loads(text)
                        if message["type"] == "snapshot":
                            self._see(message["meeting"])
            self._say(program=False)
            await asyncio.sleep(RETRY_SECONDS)

    def _see(self, meeting: dict[str, Any] | None) -> None:
        on = meeting is not None and meeting["mode"] == "meet" and meeting["length"] is None
        self._meeting = meeting["id"] if meeting and on else None
        self._say(meeting=on)
        self._changed.set()

    async def _tell_status(self) -> None:
        while self._status_file:
            write(self._status_file, self._status)
            await asyncio.sleep(STATUS_SECONDS)

    def _say(self, **now: object) -> None:
        self._status = self._status.model_copy(update=now)

    # One meeting

    async def _take_part(self, meeting: str) -> None:
        log.info("the call is on, so its sound goes to the program")
        stream = self._kept_stream(meeting)
        take_over = stream is None
        mouth = Mouth(self._open_speaker, self._from_thread(self._played.put_nowait))
        mouth.start()
        try:
            while self._meeting == meeting:
                stream = stream or Stream.new(meeting)
                write(self._stream_file, stream)
                with self._listening(stream):
                    closed = await self._be_the_microphone(stream, take_over, mouth)
                if closed is None or closed.because == "meeting_ended":
                    break
                log.warning("the program takes no sound from the call: %s", closed.message)
                self._say(problem=closed.message)
                stream, take_over = None, False
                await asyncio.sleep(REFUSED_SECONDS)
        finally:
            mouth.close()
            self._say(sound=False, problem="")
        self._over = meeting
        self._stream_file.unlink(missing_ok=True)
        log.info("the call is over")

    def _kept_stream(self, meeting: str) -> Stream | None:
        """The microphone of this meeting, if the bridge was started again in the middle of it."""
        with suppress(OSError, ValidationError):
            kept = Stream.model_validate_json(self._stream_file.read_bytes())
            if kept.meeting == meeting and kept.boot == _boot():
                return kept
        return None

    @contextmanager
    def _listening(self, stream: Stream) -> Iterator[None]:
        """Keep the call's sound. It comes whether or not the program can be reached."""
        self._kept.clear()
        enough = threading.Event()
        keep = self._from_thread(self._keep)

        def listen() -> None:
            number = -1
            told = ""
            while not enough.is_set():
                ears = None
                try:
                    ears = self._open_ears()
                    samples = ears.read()
                    number = max(number + 1, stream.due())
                    told = ""
                    while not enough.is_set():
                        keep((number, samples))
                        samples = ears.read()
                        number += 1
                except DeviceError as problem:
                    if str(problem) != told:
                        log.warning("the call can't be heard, so its sound is opened again: %s", problem)
                        told = str(problem)
                    enough.wait(RETRY_SECONDS)
                finally:
                    if ears:
                        ears.close()

        thread = threading.Thread(target=listen, name="ears", daemon=True)
        thread.start()
        try:
            yield
        finally:
            enough.set()

    def _from_thread[T](self, take: Callable[[T], None]) -> Callable[[T], None]:
        loop = asyncio.get_running_loop()

        def pass_on(what: T) -> None:
            with suppress(RuntimeError):  # the bridge is being stopped
                loop.call_soon_threadsafe(take, what)

        return pass_on

    def _keep(self, piece: tuple[int, bytes]) -> None:
        self._kept.append(piece)
        self._more.set()

    # One microphone

    async def _be_the_microphone(self, stream: Stream, take_over: bool, mouth: Mouth) -> SoundClosed | None:
        """Send its sound until the program closes it. None if the meeting ended while the program was away."""
        while self._meeting == stream.meeting:
            with suppress(OSError, WebSocketException, TimeoutError):
                async with self._connect("sound") as socket:
                    hello = SoundHello(stream=stream.stream, source="meet", page=None, take_over=take_over)
                    await socket.send(hello.model_dump_json())
                    answer = _FROM_PROGRAM.validate_json(await _next(socket))
                    if isinstance(answer, SoundClosed):
                        return answer
                    take_over = False
                    self._say(sound=True, problem="")
                    return await self._talk(socket, answer, mouth)
            self._say(sound=False)
            await asyncio.sleep(RETRY_SECONDS)
        return None

    async def _talk(self, socket: ClientConnection, ack: SoundAck, mouth: Mouth) -> SoundClosed:
        self._confirmed(ack)
        while not self._played.empty():
            self._played.get_nowait()  # the program ended those plays when the connection was lost
        sending = [
            asyncio.create_task(self._send_pieces(socket, ack.next)),
            asyncio.create_task(self._send_played(socket)),
        ]
        try:
            while True:
                frame = await _next(socket)
                if isinstance(frame, bytes):
                    mouth.piece(unpack_piece(frame, size=VOICE_BYTES)[1])
                    continue
                match _FROM_PROGRAM.validate_json(frame):
                    case SoundAck() as ack:
                        self._confirmed(ack)
                    case Play(play=play):
                        mouth.play(play)
                    case PlaySent(play=play):
                        mouth.all(play)
                    case StopPlaying(play=play):
                        mouth.stop(play)
                    case SoundClosed() as closed:
                        return closed
        finally:
            for task in sending:
                task.cancel()
            await asyncio.gather(*sending, return_exceptions=True)

    def _confirmed(self, ack: SoundAck) -> None:
        while self._kept and self._kept[0][0] < ack.next:
            self._kept.popleft()

    async def _send_pieces(self, socket: ClientConnection, start: int) -> None:
        """Send what's kept from this number on, and then whatever comes."""
        while True:
            for number, samples in tuple(self._kept):
                if number >= start:
                    await socket.send(pack_piece(number, samples))
                    start = number + 1
            self._more.clear()
            if not self._kept or self._kept[-1][0] < start:
                await self._more.wait()

    async def _send_played(self, socket: ClientConnection) -> None:
        while True:
            await socket.send((await self._played.get()).model_dump_json())
