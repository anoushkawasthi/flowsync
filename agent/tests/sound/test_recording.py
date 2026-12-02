import asyncio
import math
from pathlib import Path

import av
import numpy as np
import pytest

from buildberry.contracts.sound import MICROPHONE_BYTES, MICROPHONE_RATE
from buildberry.sound.clock import Piece
from buildberry.sound.recording import NotSound, Recording

LENGTH = 1.23
KINDS = [
    ("sound.wav", "pcm_s16le", 48_000, "stereo"),
    ("sound.mp3", "libmp3lame", 44_100, "stereo"),
    ("sound.m4a", "aac", 44_100, "mono"),
    ("sound.ogg", "libopus", 48_000, "mono"),
    ("sound.flac", "flac", 22_050, "mono"),
    ("sound.webm", "libopus", 48_000, "stereo"),
]


def make(path: Path, codec: str = "pcm_s16le", rate: int = 16_000, layout: str = "mono") -> Path:
    """A tone of 440 Hz."""
    tone = np.sin(2 * np.pi * 440 * np.arange(int(LENGTH * rate)) / rate) * 10_000
    samples = np.repeat(tone.astype(np.int16), 2 if layout == "stereo" else 1)
    with av.open(str(path), "w") as file:
        stream = file.add_stream(codec, rate=rate, layout=layout)
        assert isinstance(stream, av.AudioStream)
        frame = av.AudioFrame.from_ndarray(samples[np.newaxis], format="s16", layout=layout)
        frame.rate = rate
        resampler = av.AudioResampler(stream.format, layout, rate)
        for part in (*resampler.resample(frame), *resampler.resample(None)):
            file.mux(stream.encode(part))
        file.mux(stream.encode(None))
    return path


async def all_of(recording: Recording) -> list[Piece]:
    return [piece async for piece in recording.pieces()]


@pytest.mark.parametrize(("name", "codec", "rate", "layout"), KINDS)
async def test_any_common_kind_of_file(tmp_path: Path, name: str, codec: str, rate: int, layout: str) -> None:
    pieces = await all_of(Recording(make(tmp_path / name, codec, rate, layout), math.inf))
    assert [piece.at for piece in pieces] == [number * 20 for number in range(len(pieces))]
    assert abs(len(pieces) * 0.02 - LENGTH) < 0.1
    sound = np.frombuffer(b"".join(piece.samples for piece in pieces), np.int16)
    second = np.abs(np.fft.rfft(sound[:MICROPHONE_RATE].astype(float)))
    assert abs(int(second.argmax()) - 440) <= 1


@pytest.mark.parametrize(("speed", "expected"), [(1, LENGTH), (4, LENGTH / 4)])
async def test_it_takes_as_long_as_it_was_spoken_or_less(tmp_path: Path, speed: float, expected: float) -> None:
    recording = Recording(make(tmp_path / "sound.wav"), speed)
    now = asyncio.get_running_loop().time
    began = now()
    late = []
    async for piece in recording.pieces():
        late.append(now() - began - piece.end / 1000 / speed)
    assert min(late) > -0.005  # never before a microphone could have brought it
    assert now() - began == pytest.approx(expected, abs=0.5)


async def test_a_slow_listener_gets_everything(tmp_path: Path) -> None:
    pieces = []
    async for piece in Recording(make(tmp_path / "sound.wav"), 8).pieces():
        if piece.at == 200:
            await asyncio.sleep(0.2)
        pieces.append(piece.at)
    assert pieces == list(range(0, 1240, 20))


def test_the_last_piece_is_filled_up(tmp_path: Path) -> None:
    pieces = asyncio.run(all_of(Recording(make(tmp_path / "sound.wav"), math.inf)))
    assert len(pieces[-1].samples) == MICROPHONE_BYTES
    assert pieces[-1].samples.endswith(bytes(MICROPHONE_BYTES // 2))


def test_what_cannot_be_played_is_said(tmp_path: Path) -> None:
    text = tmp_path / "notes.txt"
    text.write_text("not sound")
    for path in (text, tmp_path / "nothing.wav", tmp_path):
        with pytest.raises(NotSound, match=path.name):
            Recording(path)
