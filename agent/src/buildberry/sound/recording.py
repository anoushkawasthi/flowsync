"""Plays a sound file as if it were a microphone."""

import asyncio
import math
from collections.abc import AsyncGenerator, Iterator
from itertools import chain
from pathlib import Path

import av
from av.audio.resampler import AudioResampler

from ..contracts.sound import MICROPHONE_BYTES, MICROPHONE_RATE, PIECE_MS
from .clock import Piece, SoundClock


class NotSound(Exception):
    """The file can't be played. The message says why, to a person."""


class Recording:
    """A source that plays a file: any common kind of sound, or a video's sound.

    Each piece comes when a microphone would have brought it, or so many times faster. A listener that's slow gets the
    pieces late and then all at once. With a speed of `math.inf` nothing is timed: each piece waits until the last one
    has been heard, so the same file always gives the same messages in the same order.
    """

    def __init__(self, path: Path, speed: float = 1) -> None:
        if not speed > 0:
            raise ValueError("the speed has to be more than 0")
        self.waits = math.isinf(speed)
        self._path = path
        self._speed = speed
        next(_pieces_of(path))  # a file that can't be played is refused here, before a meeting starts with it

    async def pieces(self) -> AsyncGenerator[Piece]:
        clock = SoundClock()
        now = asyncio.get_running_loop().time
        began = now()
        for number, samples in enumerate(_pieces_of(self._path)):
            complete = began + (number + 1) * PIECE_MS / 1000 / self._speed
            await asyncio.sleep(max(complete - now(), 0))
            if piece := clock.place(number, samples):
                yield piece


def _pieces_of(path: Path) -> Iterator[bytes]:
    """The file's sound in pieces of 20 ms, the last one filled up with silence."""
    try:
        with av.open(str(path)) as file:
            if not file.streams.audio:
                raise NotSound(f"There's no sound in {path}.")
            resampler = AudioResampler("s16", "mono", MICROPHONE_RATE)
            kept = bytearray()
            for frame in chain(file.decode(file.streams.audio[0]), [None]):  # None: give what's left
                for part in resampler.resample(frame):
                    kept += bytes(part.planes[0])[: part.samples * 2]
                while len(kept) >= MICROPHONE_BYTES:
                    yield bytes(kept[:MICROPHONE_BYTES])
                    del kept[:MICROPHONE_BYTES]
            if kept:
                yield bytes(kept.ljust(MICROPHONE_BYTES, b"\0"))
    except av.FFmpegError as error:
        raise NotSound(f"{path} can't be played: {error.strerror}.") from error
