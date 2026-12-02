import wave
from pathlib import Path

import pytest

from buildberry.contracts.sound import MICROPHONE_BYTES
from buildberry.sound.clock import Piece
from buildberry.sound.saver import Saver, cut, sound_file

LOUD = b"\x01\x02" * (MICROPHONE_BYTES // 2)


def test_one_ordinary_file_for_each_meeting(data: Path) -> None:
    with Saver("meeting-a") as saver:
        saver.save(Piece(0, LOUD))
        saver.save(Piece(3_600_000, LOUD))  # an hour was lost
    assert list((data / "sound").iterdir()) == [sound_file("meeting-a")]
    with wave.open(str(sound_file("meeting-a"))) as file:
        assert (file.getnchannels(), file.getsampwidth(), file.getframerate()) == (1, 2, 16_000)
        assert file.getnframes() == 3_600_020 * 16
    assert sound_file("meeting-a").stat().st_blocks * 512 < 1_000_000


def test_cuts_at_the_edges() -> None:
    with Saver("meeting-a") as saver:
        saver.save(Piece(0, LOUD))
        assert cut("meeting-a", 0, 20) == LOUD  # while the meeting is on
        saver.skip(60)
    assert cut("meeting-a", -50, 10) == LOUD[:320]
    assert cut("meeting-a", 10, 500) == LOUD[320:] + bytes(2 * MICROPHONE_BYTES)
    assert cut("meeting-a", 500, 600) == cut("meeting-a", 10, 5) == b""
    with pytest.raises(FileNotFoundError):
        cut("meeting-b", 0, 1)
