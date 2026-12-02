"""The saved sound: one file for each meeting, in the private data folder.

The file is `sound/<meeting>.wav`. The folder has nothing else in it, and a file is last written to when its meeting
ends. So forgetting a meeting's sound is deleting one file, and its age is the file's age.

Places in the file are times in the meeting: second 60 of the file is second 60 of the meeting, whatever was lost on the
way. What was lost or paused is silence and takes no room on the disk.
"""

import struct
from pathlib import Path
from types import TracebackType
from typing import Self

from ..contracts.base import MeetingId
from ..contracts.sound import MICROPHONE_BYTES, MICROPHONE_RATE, PIECE_MS
from ..places import data_folder
from .clock import Piece

SAMPLE = 2
"""Bytes in one sample."""
SAMPLES_IN_MS = MICROPHONE_RATE // 1000
HEADER = 44
NOT_FINISHED = 0xFFFFFFFF
"""The size in the header while the meeting is on. Players then read to the end of the file."""


def sound_file(meeting: MeetingId) -> Path:
    """Where a meeting's sound is, if it has any."""
    return data_folder("sound") / f"{meeting}.wav"


class Saver:
    """Writes a meeting's sound as it comes. What's written is there at once, also if the program is killed."""

    def __init__(self, meeting: MeetingId) -> None:
        path = sound_file(meeting)
        self._file = path.open("r+b" if path.exists() else "w+b", buffering=0)
        pieces = max(path.stat().st_size - HEADER, 0) // MICROPHONE_BYTES
        self.reached = pieces * PIECE_MS
        """How much of the meeting is saved, in milliseconds. After a stop in the middle, the sound goes on here."""
        self._write_header(NOT_FINISHED)

    def save(self, piece: Piece) -> None:
        """Put a piece at its time. What's between it and the last one is silence."""
        self._file.seek(_place(piece.at))
        self._file.write(piece.samples)
        self.reached = piece.end

    def skip(self, to: int) -> None:
        """Let the time go on without sound."""
        self._file.truncate(_place(to))
        self.reached = to

    def close(self) -> None:
        self._write_header(_place(self.reached) - HEADER)
        self._file.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        self.close()

    def _write_header(self, size: int) -> None:
        whole = min(size + HEADER - 8, NOT_FINISHED)
        second = MICROPHONE_RATE * SAMPLE
        self._file.seek(0)
        self._file.write(
            struct.pack(
                "<4sI4s4sIHHIIHH4sI",
                *(b"RIFF", whole, b"WAVE"),
                *(b"fmt ", 16, 1, 1, MICROPHONE_RATE, second, SAMPLE, SAMPLE * 8),
                *(b"data", size),
            )
        )


def cut(meeting: MeetingId, start: int, end: int) -> bytes:
    """The saved sound from `start` to `end`, as samples like those of a `Piece`.

    It can be made while the meeting is on. It's shorter if the sound begins or ends in between, and empty if there's
    none. It raises `FileNotFoundError` if the meeting's sound was deleted.
    """
    start, end = max(start, 0), max(end, 0)
    with sound_file(meeting).open("rb") as file:
        file.seek(_place(start))
        samples = file.read(max(_place(end) - _place(start), 0))
    return samples[: len(samples) // SAMPLE * SAMPLE]


def _place(at: int) -> int:
    return HEADER + at * SAMPLES_IN_MS * SAMPLE
