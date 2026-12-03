"""The live microphone and speaker. `contracts/sound.py` says what travels on their connection.

There's one `SoundLine` in the running program, and `line_of(bus)` gives it. It knows which page has the microphone, and
it stays the same when that page's connection is lost and comes back.

- **In:** while a meeting is on, the microphone's pieces go into a `LiveSound`, which `listen` reads like any source.
- **Out:** `line.play()` starts a stretch of sound. What was really heard of it comes back as `Play.heard_ms`:

      play = line.play(answer)
      play.send(samples)      # as often as there are more
      play.finish()
      played = await play.done()
"""

import asyncio
import logging
import math
import uuid
from collections import deque
from collections.abc import AsyncGenerator, Callable
from time import monotonic
from typing import Any, Literal
from weakref import WeakKeyDictionary, proxy

import numpy as np
from pydantic import TypeAdapter, ValidationError

from ..bus import Bus
from ..contracts.base import AnswerId, Pattern, PlayId
from ..contracts.events import SoundHealth
from ..contracts.sound import (
    KEEP_MS,
    MICROPHONE_BYTES,
    PIECE_MS,
    VOICE_BYTES,
    Played,
    PlaySent,
    SoundAck,
    SoundClosed,
    SoundEnd,
    SoundHello,
    SoundToProgram,
    StopPlaying,
    pack_piece,
    unpack_piece,
)
from ..contracts.sound import Play as PlayStarts
from .clock import Piece, SoundClock

log = logging.getLogger(__name__)

type Because = Literal["in_use", "taken_over", "meeting_ended", "not_valid"]

TICK_SECONDS = 0.25
"""How often the microphone is told what has arrived. It takes a longer silence for a lost connection."""

SILENT_SECONDS = 1.0
"""Without a piece for this long, the line is down, whether or not the connection says so."""

LATE_MS = 500
"""Sound that arrives this late is catching up."""

IN_TIME_MS = 300
"""It has caught up when it's no later than this."""

STUCK_SECONDS = 2.0
"""Sound that gets no less late for this long is as early as it gets, such as after the laptop was asleep."""

CLOSED_KEPT = 50
"""For how many microphones it's remembered why they were closed."""

WHY: dict[Because, str] = {
    "in_use": "Another page has the microphone.",
    "taken_over": "Another page took over the microphone.",
    "meeting_ended": "The meeting is over, so the microphone is off.",
    "not_valid": "This page and the program don't understand each other. Load the page again.",
}

_TO_PROGRAM: TypeAdapter[Any] = TypeAdapter(SoundToProgram)


class Connection:
    """One open connection, and what it still has to be sent."""

    def __init__(self) -> None:
        self._waiting: asyncio.Queue[str | bytes | None] = asyncio.Queue()
        self.closed = False

    def send(self, message: Pattern | bytes) -> None:
        if not self.closed:
            self._waiting.put_nowait(message if isinstance(message, bytes) else message.model_dump_json())

    def close(self) -> None:
        """Close it after what's still waiting. Nothing more is sent or read."""
        self.closed = True
        self._waiting.put_nowait(None)

    async def next(self) -> str | bytes | None:
        """The next thing to send, or None to close."""
        return await self._waiting.get()


class LiveSound:
    """A source whose pieces come from the microphone, whichever page has it."""

    waits = False

    def __init__(self, reached: int, first: int | None) -> None:
        """`first` is the microphone's next piece if it was already open when the meeting began."""
        self._clock = SoundClock(reached)
        self._waiting: asyncio.Queue[Piece | None] = asyncio.Queue()
        self._known = first is not None
        self.ended = False
        if first is not None:
            self._clock.new_microphone(first)

    def new_microphone(self) -> None:
        """From here on the pieces are another microphone's. The first one that arrives is the first that counts."""
        self._known = False

    def take(self, number: int, samples: bytes) -> None:
        if self.ended:
            return
        if not self._known:
            self._clock.new_microphone(number)
            self._known = True
        if piece := self._clock.place(number, samples):
            self._waiting.put_nowait(piece)

    def end(self) -> None:
        if not self.ended:
            self.ended = True
            self._waiting.put_nowait(None)

    async def pieces(self) -> AsyncGenerator[Piece]:
        """It can be read again after a listener that failed, and goes on with what nobody has read."""
        while (piece := await self._waiting.get()) is not None:
            yield piece
        self._waiting.put_nowait(None)


class Play:
    """One stretch of sound on its way to the speaker. `SoundLine.play` makes it."""

    def __init__(self, play: PlayId, answer: AnswerId | None, connection: Connection | None) -> None:
        self.id = play
        self.answer = answer
        self.heard_ms = 0
        """How much of it came out of the speaker. Only the page knows, and it says so a few times a second."""
        self.state: Literal["playing", "finished", "stopped"] = "playing"
        self._connection = connection
        self._kept = bytearray()
        self._pieces = 0
        self._all_sent = False
        self._over = asyncio.Event()
        if connection:
            connection.send(PlayStarts(play=play, answer=answer))
        else:
            self._settle("stopped")

    @property
    def takes_more(self) -> bool:
        return self.state == "playing" and not self._all_sent

    def send(self, samples: bytes) -> None:
        """More of it, of any length: one channel, 24,000 samples a second, 16 bits each. Ignored once it's over."""
        if self.takes_more:
            self._kept += samples
            while len(self._kept) >= VOICE_BYTES:
                self._send_piece()

    def finish(self) -> None:
        """That was all of it."""
        if self.takes_more:
            if self._kept:
                self._kept.extend(bytes(VOICE_BYTES - len(self._kept)))
                self._send_piece()
            self._all_sent = True
            if self._connection:
                self._connection.send(PlaySent(play=self.id, pieces=self._pieces))

    def stop(self) -> None:
        """Make the speaker silent at once."""
        if self.state == "playing":
            self._all_sent = True
            self._kept.clear()
            if self._connection:
                self._connection.send(StopPlaying(play=self.id))

    async def done(self) -> Played:
        """Wait until it's over, and say how much of it was heard.

        While the connection is down that can take until it's back, or until the microphone is closed.
        """
        await self._over.wait()
        return Played(play=self.id, heard_ms=self.heard_ms, state=self.state)

    def _send_piece(self) -> None:
        if self._connection:
            self._connection.send(pack_piece(self._pieces, bytes(self._kept[:VOICE_BYTES])))
        del self._kept[:VOICE_BYTES]
        self._pieces += 1

    def _moved(self, connection: Connection) -> None:
        """The connection was lost and this is the new one. What was on its way is gone, so the play ends here."""
        self._connection = connection
        self.stop()

    def _played(self, played: Played) -> None:
        self.heard_ms = max(self.heard_ms, played.heard_ms)
        if played.state != "playing":
            self._settle(played.state)

    def _settle(self, state: Literal["finished", "stopped"]) -> None:
        if self.state == "playing":
            self.state = state
            self._over.set()


class _Microphone:
    """The microphone that's open, for as long as one page keeps it."""

    def __init__(self, hello: SoundHello, now: float) -> None:
        self.stream = hello.stream
        self.page = hello.page
        self.from_call = hello.source == "meet"
        self.connection: Connection | None = None
        self.next = 0
        self.last = now
        """When something last arrived from it."""
        self.late_ms = 0.0
        self._began: float | None = None
        """When its first piece began, going by the pieces that came soonest."""
        self._least = math.inf
        self._least_at = now
        self.catching_up = False

    def arrived(self, number: int, now: float) -> None:
        """Work out how late this piece is. Its number says when it was spoken."""
        self.next = number + 1
        self.last = now
        began = now - self.next * PIECE_MS / 1000
        if self._began is None or began < self._began:
            self._began = began
        elif not self.catching_up:
            self._began += (began - self._began) / 500  # the laptop's clock and this one drift apart
        self.late_ms = (began - self._began) * 1000
        if not self.catching_up and self.late_ms > LATE_MS:
            self.catching_up = True
            self._least, self._least_at = math.inf, now
        if self.catching_up:
            if self.late_ms < self._least - 50:
                self._least, self._least_at = self.late_ms, now
            if self.late_ms < IN_TIME_MS:
                self.catching_up = False
            elif now - self._least_at > STUCK_SECONDS:
                self.catching_up = False
                self._began, self.late_ms = began, 0.0

    def down(self, now: float) -> bool:
        return self.connection is None or now - self.last > SILENT_SECONDS

    def behind(self, now: float) -> int:
        """Milliseconds of sound still to come. The page keeps no more than `KEEP_MS`."""
        if self.down(now):
            spoken = now - (self._began if self._began is not None else self.last)
            return min(max(round(spoken * 1000) - self.next * PIECE_MS, 0), KEEP_MS)
        return min(round(self.late_ms), KEEP_MS) if self.catching_up else 0


class SoundLine:
    """The one microphone and speaker the program has."""

    def __init__(self, bus: Bus, clock: Callable[[], float] = monotonic) -> None:
        self.on = False
        """Whether the sound part is running. Until then every microphone is refused."""
        self._bus = proxy(bus)  # so that `_LINES` lets go of both
        self._now = clock
        self._microphone: _Microphone | None = None
        self._live: LiveSound | None = None
        self._last_words = False
        self._plays: dict[PlayId, Play] = {}
        self._level = 0.0
        self._noise_at = 0.0
        self._told: SoundHealth | None = None
        self._closed: deque[tuple[str, Because]] = deque(maxlen=CLOSED_KEPT)

    # For the part that runs a meeting

    def begin(self, reached: int) -> LiveSound:
        """A meeting is on. From now on the microphone's sound counts, also if it's opened later."""
        there = self._microphone
        self._live = LiveSound(reached, there.next if there and there.next else None)
        self._last_words = False
        return self._live

    def finish(self) -> None:
        """Somebody ended the meeting. Its sound ends now, or when the sound that's still to come has arrived."""
        self._last_words = True
        self._end_if_all_is_here()

    def _end_if_all_is_here(self) -> None:
        if self._live and self._last_words and self.health().state in ("off", "connected"):
            self._live.end()

    def meeting_ended(self) -> None:
        """The meeting is over, so the microphone is closed."""
        if self._live:
            self._live.end()
            self._live = None
            self._close_microphone("meeting_ended")

    @property
    def from_call(self) -> bool:
        """Whether the sound comes from a Google Meet call."""
        return self._microphone is not None and self._microphone.from_call

    def silent_seconds(self) -> float:
        """How long the open microphone has brought nothing at all, not even the noise of a quiet room."""
        return self._now() - self._noise_at

    def health(self) -> SoundHealth:
        microphone, now = self._microphone, self._now()
        if microphone is None:
            return SoundHealth(state="off", level=0, behind=0, microphone=None)
        state: Literal["connected", "reconnecting", "catching_up"] = "connected"
        if microphone.down(now):
            state = "reconnecting"
        elif microphone.catching_up:
            state = "catching_up"
        level = 0.0 if state == "reconnecting" else round(self._level, 3)
        return SoundHealth(state=state, level=level, behind=microphone.behind(now), microphone=microphone.page)

    async def run(self) -> None:
        """Confirm what has arrived and say how the sound is doing, until it's cancelled."""
        self.on = True
        try:
            while True:
                await asyncio.sleep(TICK_SECONDS)
                self.tick()
        finally:
            self.on = False

    def tick(self) -> None:
        microphone = self._microphone
        if microphone:
            if microphone.connection:
                microphone.connection.send(SoundAck(next=microphone.next))
            elif self._live is None and self._now() - microphone.last > KEEP_MS / 1000:
                self._microphone = None  # nobody is waiting for it
                self._stop_plays()
        self._end_if_all_is_here()
        self._tell()
        self._level *= 0.6

    def _tell(self) -> None:
        health = self.health()
        if self.on and health != self._told:
            self._told = health
            self._bus.publish(health)

    # For the parts that speak

    def play(self, answer: AnswerId | None = None) -> Play:
        """Start a stretch of sound. It comes after what's still playing.

        The one before has to be finished or stopped first. Without a connection this one is over at once, unheard.
        """
        if any(play.takes_more for play in self._plays.values()):
            raise RuntimeError("the last play hasn't been finished or stopped")
        connection = self._microphone.connection if self._microphone else None
        play = Play(f"play-{uuid.uuid4().hex[:12]}", answer, connection)
        if connection:
            self._plays[play.id] = play
        return play

    def _stop_plays(self) -> None:
        for play in self._plays.values():
            play._settle("stopped")
        self._plays.clear()

    # For the connections

    def read(self, connection: Connection, text: str | None, sound: bytes | None) -> None:
        """Take in one frame."""
        if connection.closed:
            return
        try:
            if sound is not None:
                self._take(connection, sound)
                return
            match _TO_PROGRAM.validate_json(text or ""):
                case SoundHello() as hello:
                    self._open(connection, hello)
                case Played() as played:
                    self._owner(connection)
                    if play := self._plays.get(played.play):
                        play._played(played)
                        if play.state != "playing":
                            del self._plays[play.id]
                case SoundEnd():
                    self._owner(connection)
                    self._forget_microphone()
                    connection.close()
        except ValueError as problem:
            kind = problem.errors()[0]["msg"] if isinstance(problem, ValidationError) else problem
            log.warning("a sound connection sent something that isn't in the pattern: %s", kind)
            if self._has(connection):
                self._close_microphone("not_valid")
            else:
                self._refuse(connection, "not_valid")

    def lost(self, connection: Connection) -> None:
        """This connection is gone. If it had the microphone, that's expected back."""
        connection.closed = True
        if self._has(connection):
            assert self._microphone
            self._microphone.connection = None
            self._tell()

    def _has(self, connection: Connection) -> bool:
        return self._microphone is not None and self._microphone.connection is connection

    def _owner(self, connection: Connection) -> _Microphone:
        if not self._has(connection):
            raise ValueError("`sound_hello` comes first")
        assert self._microphone
        return self._microphone

    def _open(self, connection: Connection, hello: SoundHello) -> None:
        if self._has(connection):
            raise ValueError("`sound_hello` came twice")
        if not self.on:
            self._refuse(connection, "not_valid", "This copy of the program takes no sound.")
            return
        there, now = self._microphone, self._now()
        if there and there.stream == hello.stream:
            if there.connection:
                there.connection.close()
            there.page = hello.page
        else:
            closed = dict(self._closed).get(hello.stream)
            if closed and not hello.take_over:
                self._refuse(connection, closed)
                return
            if there and not hello.take_over and (there.connection or now - there.last < KEEP_MS / 1000):
                self._refuse(connection, "in_use")
                return
            if there:
                self._close_microphone("taken_over")
            there = self._microphone = _Microphone(hello, now)
            self._noise_at = now
            if self._live:
                self._live.new_microphone()
        there.connection = connection
        connection.send(SoundAck(next=there.next))
        for play in self._plays.values():
            play._moved(connection)
        self._tell()

    def _take(self, connection: Connection, frame: bytes) -> None:
        microphone = self._owner(connection)
        number, samples = unpack_piece(frame, size=MICROPHONE_BYTES)
        if number < microphone.next:
            return
        was = microphone.catching_up
        microphone.arrived(number, self._now())
        self._level = max(self._level, loudness(samples))
        if any(samples):
            self._noise_at = microphone.last
        if self._live:
            self._live.take(number, samples)
        if was != microphone.catching_up or (self._told and self._told.state == "reconnecting"):
            self._tell()

    def _refuse(self, connection: Connection, because: Because, message: str | None = None) -> None:
        connection.send(SoundClosed(because=because, message=message or WHY[because]))
        connection.close()

    def _close_microphone(self, because: Because) -> None:
        microphone = self._microphone
        if microphone:
            self._closed.append((microphone.stream, because))
            if microphone.connection:
                self._refuse(microphone.connection, because)
            self._forget_microphone()

    def _forget_microphone(self) -> None:
        self._microphone = None
        self._level = 0.0
        self._stop_plays()
        self._tell()


def loudness(samples: bytes) -> float:
    """From 0 for silence to 1 for as loud as it gets, in even steps for the ear."""
    sound = np.frombuffer(samples, np.int16).astype(np.float32) / 32768
    strength = float(np.sqrt(np.mean(sound * sound)))
    return min(max(1 + math.log10(strength) / 3, 0.0), 1.0) if strength > 0 else 0.0


_LINES: WeakKeyDictionary[Bus, SoundLine] = WeakKeyDictionary()


def line_of(bus: Bus) -> SoundLine:
    """The sound line of the program that has this bus."""
    if bus not in _LINES:
        _LINES[bus] = SoundLine(bus)
    return _LINES[bus]
