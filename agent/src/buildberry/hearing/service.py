"""What the two speech services have in common: the sound they still need, the lines they hear, and staying connected.

A service takes a meeting's sound over a websocket and answers while it listens. When the connection drops, the sound
waits here, and what the service hadn't settled yet is sent again on the next one.
"""

import asyncio
import logging
import uuid
from abc import ABC, abstractmethod
from collections import deque
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from typing import ClassVar, Literal

from pydantic import SecretStr
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, InvalidHandshake, InvalidStatus

from ..contracts.events import Line, ServiceHealth
from ..contracts.sound import MICROPHONE_BYTES, PIECE_MS
from ..sound.clock import Piece, ServiceClock
from .letters import EnglishLetters

log = logging.getLogger(__name__)

AT_ONCE = 5
"""How many pieces of sound go into one message, if they're there: 100 ms."""
IDLE_SECONDS = 1.0
"""How long sound is waited for before a service may get something else in its place."""
A_PAUSE = 3
"""After so many of those, a service is told to settle what it has: listening was paused, or a microphone is gone.

Earlier would cut a word in two whenever a network is slow for a moment.
"""
PING_SECONDS = 5.0
"""How often a connection is tried, and how long an answer may take. A line that went dead is noticed this way."""
WAITS = (0.2, 0.5, 1, 2, 5)
"""Seconds before each next try to connect. The last one is for all that follow."""
REFUSED_WAIT = 30.0
"""Seconds before the next try after the service said no, such as when its money is used up."""
GIVES_UP_AFTER = 20.0
"""Seconds. Once the sound has ended, the last words aren't waited for any longer than this without a connection."""

LATE = 4000
"""Milliseconds. With more sound than this that was sent and isn't heard yet, the health says that it's slow."""

type State = Literal["ok", "slow", "down"]
type Tell = Callable[[ServiceHealth], None]


class Dropped(Exception):
    """The connection is gone, and a new one may work."""


class Refused(Exception):
    """The service said no, and a person has to do something about it. The message says what."""


class Backlog:
    """The meeting's sound on its way to a service. It's kept until the service has settled what was said in it."""

    def __init__(self) -> None:
        self.clock = ServiceClock()
        self.over = asyncio.Event()
        """There's no more sound to come. Some may still have to be sent."""
        self._to_send: deque[Piece] = deque()
        self._sent: deque[Piece] = deque()
        self._settled = 0
        """Where the first piece of `_sent` begins in the service's time."""
        self._more = asyncio.Event()

    async def fill(self, pieces: AsyncIterator[Piece]) -> None:
        async for piece in pieces:
            self._to_send.append(piece)
            if len(self._to_send) >= AT_ONCE:
                self._more.set()
        self.over.set()
        self._more.set()

    async def take(self) -> bytes | None:
        """The next sound to send. It's empty if none came for a while, and None after the last."""
        if len(self._to_send) < AT_ONCE and not self.over.is_set():
            self._more.clear()
            with suppress(TimeoutError):
                await asyncio.wait_for(self._more.wait(), IDLE_SECONDS)
        if self.over.is_set() and not self._to_send:
            return None
        samples = b""
        for _ in range(min(AT_ONCE, len(self._to_send))):
            piece = self._to_send.popleft()
            self.clock.sent(piece)
            self._sent.append(piece)
            samples += piece.samples
        return samples

    @property
    def sent(self) -> int:
        """How much sound the service was sent on this connection, in milliseconds."""
        return self._settled + len(self._sent) * PIECE_MS

    def silence(self, milliseconds: int) -> bytes:
        """Silence to send while no sound comes. It has a place in the service's time like any sound."""
        at = self._sent[-1].end if self._sent else 0
        pieces = [Piece(at + ms, bytes(MICROPHONE_BYTES)) for ms in range(0, milliseconds, PIECE_MS)]
        for piece in pieces:
            self.clock.sent(piece)
        self._sent.extend(pieces)
        return b"".join(piece.samples for piece in pieces)

    def settle(self, until: int) -> None:
        """The service won't change what it heard before this, in its own time."""
        while self._sent and self._settled + PIECE_MS <= until:
            self._sent.popleft()
            self._settled += PIECE_MS

    def send_again(self) -> None:
        """The next connection knows nothing of this one, so it gets all that wasn't settled."""
        self._to_send.extendleft(reversed(self._sent))
        self._sent.clear()
        self._settled = 0
        self.clock.connected()


@dataclass(frozen=True, slots=True)
class Part:
    """What a service has heard of one line."""

    text: str
    """As the service wrote it."""
    start: int
    end: int
    speaker: str | None
    settled: bool


class Lines:
    """The meeting's lines as a service hears them, with their IDs and in English letters."""

    def __init__(self, letters: EnglishLetters, say: Callable[[Line], None]) -> None:
        self._letters = letters
        self._say = say
        self._name = uuid.uuid4().hex[:8]  # so that no other run of the program gives the same IDs
        self._settled = 0
        self._open: list[Line] = []

    def hear(self, parts: Sequence[Part]) -> None:
        """All that's known after the lines that were settled before. The settled ones come first."""
        for part in parts:
            if part.settled:
                self._tell(0, part)
                del self._open[0]
                self._settled += 1
        still_open = [part for part in parts if not part.settled]
        for place, part in enumerate(still_open):
            self._tell(place, part)
        # A voice that turns out to be the one before it leaves a line without words. The next line takes its place.
        for place in range(len(still_open), len(self._open)):
            self._change(place, self._open[place].model_copy(update={"text": ""}))

    def end(self) -> None:
        """Keep what's still open as it was last heard."""
        for line in self._open:
            self._say(line.model_copy(update={"settled": True}))
        self._settled += len(self._open)
        self._open.clear()

    def _tell(self, place: int, part: Part) -> None:
        line = Line(
            id=f"line-{self._name}-{self._settled + place + 1}",
            speaker=part.speaker,
            text=self._letters(part.text.strip()),
            start=part.start,
            end=part.end,
            settled=part.settled,
        )
        if place == len(self._open):
            self._open.append(line)
            self._say(line)
        else:
            self._change(place, line)

    def _change(self, place: int, line: Line) -> None:
        if line != self._open[place]:
            self._open[place] = line
            self._say(line)


class Conversation(ABC):
    """One meeting's talk with a service, over as many connections as it takes."""

    def __init__(self, backlog: Backlog, lines: Lines) -> None:
        self.backlog = backlog
        self.lines = lines

    behind = 0
    """How much sound was sent and isn't heard yet, in milliseconds, if the service says so."""

    @abstractmethod
    def address(self) -> str:
        """Where the next connection goes."""

    @abstractmethod
    async def begin(self, socket: ClientConnection) -> None:
        """Say what has to be said before any sound."""

    @abstractmethod
    async def send(self, socket: ClientConnection, samples: bytes) -> None:
        """Send some sound."""

    @abstractmethod
    async def send_idle(self, socket: ClientConnection, seconds: int) -> None:
        """No sound came for this many seconds. It's called for each of them."""

    @abstractmethod
    async def send_end(self, socket: ClientConnection) -> None:
        """Say that there's no more sound, so the last words are wanted."""

    @abstractmethod
    def answered(self, message: str | bytes) -> bool:
        """Take in an answer. True if it was the last one. It raises `Dropped` or `Refused` if that's what it says."""

    @abstractmethod
    def dropped(self) -> None:
        """The connection is gone. Get ready for the next one."""


class LiveService(ABC):
    """A speech service that hears a meeting while it goes on. It's a `Hearing`."""

    fastest = 1.0
    name: ClassVar[str]
    """What people call it."""
    address: str
    """Where it is. A test puts its own here."""

    def __init__(self, key: SecretStr, words: Sequence[str], tell: Tell) -> None:
        self._key = key
        self._words = words
        self._tell = tell
        self._state: State | None = None

    @abstractmethod
    def _headers(self) -> Mapping[str, str]:
        """What proves who is asking."""

    @abstractmethod
    def _conversation(self, backlog: Backlog, lines: Lines) -> Conversation: ...

    async def hear(self, pieces: AsyncIterator[Piece]) -> AsyncGenerator[Line]:
        heard: asyncio.Queue[Line | None] = asyncio.Queue()
        working = asyncio.create_task(self._work(pieces, heard.put_nowait))
        working.add_done_callback(lambda _: heard.put_nowait(None))
        try:
            while (line := await heard.get()) is not None:
                yield line
            await working
        finally:
            working.cancel()
            await asyncio.wait([working])

    async def _work(self, pieces: AsyncIterator[Piece], say: Callable[[Line], None]) -> None:
        backlog = Backlog()
        async with asyncio.TaskGroup() as group:
            group.create_task(backlog.fill(pieces))
            letters = await asyncio.to_thread(EnglishLetters, self._words)  # reading the word lists takes a moment
            lines = Lines(letters, say)
            await self._stay_connected(self._conversation(backlog, lines))
            lines.end()

    async def _stay_connected(self, conversation: Conversation) -> None:
        now = asyncio.get_running_loop().time
        failed = 0
        ended_at: float | None = None

        def it_works() -> None:
            nonlocal failed, ended_at
            failed, ended_at = 0, None
            if conversation.behind > (LATE if self._state == "ok" else LATE // 2):
                note = f"{self.name} is catching up, so the text comes late."
                state: State = "slow"
            else:
                state, note = "ok", ""
            if state != self._state:
                log.info("%s hears: %s", self.name, state)
                self._tell_state(state, note)

        while True:
            try:
                await self._connect(conversation, it_works)
                return
            except Refused as problem:
                wait, why = REFUSED_WAIT, str(problem).rstrip(".")
            except Dropped as problem:
                wait, why = WAITS[min(failed, len(WAITS) - 1)], str(problem).rstrip(".")
            except (ConnectionClosed, InvalidHandshake, OSError, TimeoutError) as problem:
                log.info("%s: %r", self.name, problem)
                wait, why = WAITS[min(failed, len(WAITS) - 1)], "the connection was lost"
            failed += 1
            log.warning("%s can't hear: %s. Trying again in %s s", self.name, why, wait)
            self._tell_state("down", f"{self.name} can't hear: {why}. The sound is kept until it can.")
            conversation.dropped()
            if conversation.backlog.over.is_set():
                ended_at = ended_at or now()
                if now() + wait - ended_at > GIVES_UP_AFTER:
                    log.error("%s didn't come back, so the last words weren't heard", self.name)
                    return
                await asyncio.sleep(wait)
            else:  # when the sound ends, there's no time to lose
                with suppress(TimeoutError):
                    await asyncio.wait_for(conversation.backlog.over.wait(), wait)

    async def _connect(self, conversation: Conversation, it_works: Callable[[], None]) -> None:
        """One connection. It returns when everything has been heard."""
        try:
            async with connect(
                conversation.address(),
                additional_headers=self._headers(),
                open_timeout=PING_SECONDS,
                ping_interval=PING_SECONDS,
                ping_timeout=PING_SECONDS,
                close_timeout=1,
            ) as socket:
                with suppress(ConnectionClosed):  # the answers say why, so they're read first
                    await conversation.begin(socket)
                sending = asyncio.create_task(_send(socket, conversation))
                try:
                    while True:
                        # After the end of the sound the last answers come soon or not at all.
                        answer = await asyncio.wait_for(socket.recv(), GIVES_UP_AFTER if sending.done() else None)
                        finished = _take_in(conversation, answer)
                        it_works()
                        if finished:
                            return
                finally:
                    sending.cancel()
                    await asyncio.wait([sending])
        except InvalidStatus as problem:
            status = problem.response.status_code
            if status in (400, 401, 402, 403):
                raise Refused(f"it answered {status}, so check its key and its account") from None
            raise Dropped(f"it answered {status}") from None

    def _tell_state(self, state: State, note: str) -> None:
        self._state = state
        self._tell(ServiceHealth(name="hearing", label="Hearing", state=state, note=note))


def _take_in(conversation: Conversation, answer: str | bytes) -> bool:
    try:
        return conversation.answered(answer)
    except (ValueError, KeyError) as problem:  # not what its documents say, and no reason to stop hearing
        log.exception("an answer can't be read")
        raise Dropped("an answer can't be read") from problem


async def _send(socket: ClientConnection, conversation: Conversation) -> None:
    """Send the sound as it comes. If the connection goes, whoever reads the answers notices."""
    idle = 0
    with suppress(ConnectionClosed):
        while (samples := await conversation.backlog.take()) is not None:
            if samples:
                idle = 0
                await conversation.send(socket, samples)
            else:
                idle += 1
                await conversation.send_idle(socket, idle)
        await conversation.send_end(socket)
