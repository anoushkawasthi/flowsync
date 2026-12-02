"""The meeting's time, counted from its sound and never from a clock on the wall."""

from bisect import bisect_left, bisect_right
from dataclasses import dataclass

from ..contracts.sound import MICROPHONE_BYTES, PIECE_MS


@dataclass(frozen=True, slots=True)
class Piece:
    """20 ms of the meeting's sound: one channel, 16,000 samples a second, 16 bits each."""

    at: int
    """Where it begins in the meeting, in milliseconds."""
    samples: bytes

    def __post_init__(self) -> None:
        if len(self.samples) != MICROPHONE_BYTES:
            raise ValueError(f"a piece of sound can't have {len(self.samples)} bytes")

    @property
    def end(self) -> int:
        return self.at + PIECE_MS


class SoundClock:
    """Gives numbered pieces their time in the meeting.

    One microphone numbers its pieces without a break, also while its connection is down. So a missing number is lost
    sound, and the time jumps over it. When another microphone takes over, the time goes on from where it was.
    """

    def __init__(self, reached: int = 0) -> None:
        """`reached` is how much sound the meeting already has, if the program was stopped in the middle of it."""
        self.reached = reached
        """Where the last piece ended."""
        self._first = 0
        self._began = reached

    def new_microphone(self, first: int = 0) -> None:
        """From here on the pieces are another microphone's. `first` is the number of the first one that counts."""
        self._first = first
        self._began = self.reached

    @property
    def next(self) -> int:
        """The number of the piece that's due now."""
        return self._first + (self.reached - self._began) // PIECE_MS

    def place(self, number: int, samples: bytes) -> Piece | None:
        """The piece at its time, or None if it came before: after a lost connection some may come twice."""
        if number < self.next:
            return None
        piece = Piece(self._began + (number - self._first) * PIECE_MS, samples)
        self.reached = piece.end
        return piece


class ServiceClock:
    """Turns a speech service's own times into the meeting's.

    A service counts the sound it was sent since it was connected, so its times start at 0 on every connection and
    leave out whatever was lost on the way.
    """

    def __init__(self) -> None:
        self._sent = 0
        self._starts: list[int] = []
        """Where each unbroken stretch begins in the service's time."""
        self._at: list[int] = []
        """Where the same stretches begin in the meeting."""

    def connected(self) -> None:
        """It's a new connection."""
        self._sent = 0
        self._starts.clear()
        self._at.clear()

    def sent(self, piece: Piece) -> None:
        """The service was sent this piece."""
        if not self._at or piece.at != self._at[-1] + self._sent - self._starts[-1]:
            self._starts.append(self._sent)
            self._at.append(piece.at)
        self._sent += PIECE_MS

    def span(self, start: int, end: int) -> tuple[int, int]:
        """Where something is in the meeting that the service heard from `start` to `end`.

        A time after everything it was sent counts as the end of that.
        """
        if not self._at:
            raise ValueError("the service was sent no sound on this connection")
        start, end = min(start, self._sent), min(end, self._sent)
        # What begins exactly where a stretch was lost begins after it, and what ends there ends before it.
        first = max(bisect_right(self._starts, start) - 1, 0)
        last = max(bisect_left(self._starts, end) - 1, 0)
        begins = self._at[first] + start - self._starts[first]
        return begins, max(begins, self._at[last] + end - self._starts[last])
