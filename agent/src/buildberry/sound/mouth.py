"""Plays what the program says on a sound device, and counts how much of it really came out.

The device is never left without sound: between plays it gets silence. So it always has the same small amount waiting,
which is what makes the count exact and an answer start at once.
"""

import logging
import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from ..contracts.base import PlayId
from ..contracts.sound import PIECE_MS, VOICE_BYTES, Played
from .pulse import DeviceError

log = logging.getLogger(__name__)

SILENCE = bytes(VOICE_BYTES)
TELL_PIECES = 10
"""After how many pieces it says again how much was heard."""
REMEMBERED = 50
"""How many plays that are over it can still answer for."""
OPEN_AGAIN_SECONDS = 1.0


class Speaker(Protocol):
    """A device that sound comes out of."""

    def write(self, samples: bytes) -> None:
        """Take one piece. Waits while the device has enough."""

    def waiting_ms(self) -> int:
        """How much of what it took hasn't come out yet."""

    def drop(self) -> None:
        """Be silent now, and forget what hasn't come out."""

    def close(self) -> None: ...


@dataclass
class _Play:
    id: PlayId
    waiting: deque[bytes] = field(default_factory=deque)
    came: int = 0
    heard: int = 0
    """In pieces, like `came`."""
    all_came: bool = False
    stopped: bool = False

    def played(self, state: str) -> Played:
        return Played.model_validate({"play": self.id, "heard_ms": self.heard * PIECE_MS, "state": state})


class Mouth:
    """What's said into the call. Its own thread does the playing, because the device makes it wait."""

    def __init__(self, open_speaker: Callable[[], Speaker], tell: Callable[[Played], None]) -> None:
        """`tell` is called from the thread."""
        self._open = open_speaker
        self._tell = tell
        self._lock = threading.Lock()
        self._plays: deque[_Play] = deque()
        """What isn't over, in the order it's heard."""
        self._over: dict[PlayId, Played] = {}
        self._given: deque[tuple[_Play | None, bytes]] = deque()
        """What the device has and nobody has heard yet, piece by piece. Silence belongs to no play."""
        self._closed = threading.Event()
        self._thread = threading.Thread(target=self._run, name="mouth", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def close(self) -> None:
        self._closed.set()
        self._thread.join(timeout=2)

    # What the program asks for

    def play(self, play: PlayId) -> None:
        """The pieces that come now are this play's."""
        with self._lock:
            self._plays.append(_Play(play))

    def piece(self, samples: bytes) -> None:
        with self._lock:
            if self._plays and not self._plays[-1].all_came:
                self._plays[-1].waiting.append(samples)
                self._plays[-1].came += 1

    def all(self, play: PlayId) -> None:
        with self._lock:
            for one in self._plays:
                if one.id == play:
                    one.all_came = True

    def stop(self, play: PlayId) -> None:
        """Be silent at once. It's answered with how much was heard, also for a play that's over or never arrived."""
        with self._lock:
            for one in self._plays:
                if one.id == play:
                    one.stopped = one.all_came = True
                    return
            answer = self._over.get(play) or Played(play=play, heard_ms=0, state="stopped")
        self._tell(answer)

    # The thread

    def _run(self) -> None:
        speaker: Speaker | None = None
        told = ""
        pieces = 0
        while not self._closed.is_set():
            try:
                if speaker is None:
                    speaker = self._open()
                    told = ""
                self._stop_the_stopped(speaker)
                play, samples = self._next()
                self._given.append((play, samples))
                speaker.write(samples)
                self._count(speaker)
                pieces += 1
                self._say(everything=pieces % TELL_PIECES == 0)
            except DeviceError as problem:
                if str(problem) != told:
                    log.warning("the speaker doesn't work, so it's opened again: %s", problem)
                    told = str(problem)
                if speaker:
                    speaker.close()
                    speaker = None
                self._put_back()
                self._stop_the_stopped(None)
                self._say(everything=False)
                self._closed.wait(OPEN_AGAIN_SECONDS)
        if speaker:
            speaker.close()

    def _next(self) -> tuple[_Play | None, bytes]:
        with self._lock:
            for play in self._plays:
                if play.waiting:
                    return play, play.waiting.popleft()
                if not play.all_came:
                    break  # the rest of it is on its way
        return None, SILENCE

    def _count(self, speaker: Speaker) -> None:
        """Whatever the device has no more was heard."""
        still = -(-speaker.waiting_ms() // PIECE_MS)
        while len(self._given) > still:
            play, _ = self._given.popleft()
            if play:
                play.heard += 1

    def _stop_the_stopped(self, speaker: Speaker | None) -> None:
        with self._lock:
            stopped = [play for play in self._plays if play.stopped and (play.waiting or self._has(play))]
        if not stopped:
            return
        if speaker and any(self._has(play) for play in stopped):
            self._count(speaker)
            speaker.drop()
        self._put_back()
        with self._lock:
            for play in stopped:
                play.waiting.clear()

    def _has(self, play: _Play) -> bool:
        return any(one is play for one, _ in self._given)

    def _put_back(self) -> None:
        """The device lost what it had, so it's to be played again."""
        with self._lock:
            while self._given:
                play, samples = self._given.pop()
                if play:
                    play.waiting.appendleft(samples)

    def _say(self, everything: bool) -> None:
        """Say which plays are over, and now and then how far the one is that's being heard."""
        said = []
        with self._lock:
            for play in tuple(self._plays):
                finished = play.all_came and play.heard == play.came
                if finished or (play.stopped and not play.waiting and not self._has(play)):
                    self._plays.remove(play)
                    over = play.played("finished" if finished else "stopped")
                    self._over[play.id] = over
                    said.append(over)
                elif everything and play.heard:
                    said.append(play.played("playing"))
            for old in tuple(self._over)[:-REMEMBERED]:
                del self._over[old]
        for played in said:
            self._tell(played)
