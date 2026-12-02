"""A meeting's sound on its way in, from a microphone whose connection isn't always there."""

import asyncio
import math
from collections.abc import AsyncGenerator, AsyncIterator, Sequence
from itertools import pairwise

import numpy as np
import pytest

from buildberry.bus import Bus
from buildberry.contracts.base import Pattern
from buildberry.contracts.events import Heard, Line, PauseListening, SoundLost
from buildberry.contracts.inside import SoundReached
from buildberry.contracts.sound import MICROPHONE_BYTES, MICROPHONE_RATE, pack_piece, unpack_piece
from buildberry.hearing.base import Hearing
from buildberry.hearing.dialogue import VERSIONS, Version, dialogue, lines_of, sound_of
from buildberry.hearing.script import ScriptedHearing
from buildberry.sound.clock import Piece, ServiceClock, SoundClock
from buildberry.sound.recording import Recording
from buildberry.sound.saver import Saver, cut, sound_file
from buildberry.sound.source import Source, listen

MEETING = "meeting-test"

SAID = [(1000, 2500), (3000, 4200), (5000, 6100), (8000, 9300)]
LENGTH = 10_000


def said(number: int) -> Line:
    start, end = SAID[number]
    return Line(id=f"line-{number}", speaker="speaker-1", text="ek do teen chaar", start=start, end=end, settled=True)


def pitch(number: int) -> int:
    return 500 + 250 * number


def spoken() -> bytes:
    """Ten seconds of sound in which each line is a tone of its own."""
    time = np.arange(LENGTH * 16) / MICROPHONE_RATE
    sound = np.zeros(len(time))
    for number, (start, end) in enumerate(SAID):
        within = slice(start * 16, end * 16)
        sound[within] = np.sin(2 * np.pi * pitch(number) * time[within]) * 10_000
    return sound.astype(np.int16).tobytes()


def has_line(samples: bytes, number: int, length: int) -> bool:
    """Whether a cut is this line's tone from its first moment to its last, and nothing else."""
    sound = np.frombuffer(samples, np.int16).astype(float)
    if abs(len(sound) / 16 - length) > 1:
        return False
    for moment in np.array_split(sound, 10):
        waves = np.abs(np.fft.rfft(moment))
        loudest = waves.argmax() * MICROPHONE_RATE / len(moment)
        if abs(loudest - pitch(number)) > 20 or np.abs(moment).max() < 9000:
            return False
    return True


class Microphone:
    """Brings numbered pieces as frames, some never and some again after a lost connection."""

    waits = False

    def __init__(
        self, lost: Sequence[tuple[int, int]] = (), offline: tuple[int, int] = (0, 0), reached: int = 0
    ) -> None:
        self._lost = lost
        self._offline = offline
        self._reached = reached

    def _frames(self) -> list[bytes]:
        sound = spoken()
        frames = []
        for number in range(LENGTH // 20):
            at = number * 20
            if not any(start <= at < end for start, end in self._lost):
                start = number * MICROPHONE_BYTES
                frames.append(pack_piece(number, sound[start : start + MICROPHONE_BYTES]))
        return frames

    async def pieces(self) -> AsyncGenerator[Piece]:
        clock = SoundClock(self._reached)
        clock.new_microphone(self._reached // 20)
        before: list[bytes] = []
        for frame in self._frames():
            number, samples = unpack_piece(frame, size=MICROPHONE_BYTES)
            start, end = self._offline
            if start <= number * 20 < end:
                before.append(frame)  # kept by the sender
                continue
            if before:
                await asyncio.sleep(0.05)
                again = [unpack_piece(kept, size=MICROPHONE_BYTES) for kept in before]
                for kept_number, kept_samples in [*again[:5], *again]:
                    if piece := clock.place(kept_number, kept_samples):
                        yield piece
                before = []
            await asyncio.sleep(0)
            if piece := clock.place(number, samples):
                yield piece


class Service:
    """A made-up speech service that finds tones. Its times are its own: they count only what it was sent."""

    fastest = math.inf

    def __init__(self, reconnect_at: int) -> None:
        self._reconnect_at = reconnect_at

    async def hear(self, pieces: AsyncIterator[Piece]) -> AsyncGenerator[Line]:
        clock = ServiceClock()
        sent = 0
        began: int | None = None
        number = 0
        async for piece in pieces:
            if piece.at == self._reconnect_at:
                clock.connected()
                sent = 0
            loud = bool(np.abs(np.frombuffer(piece.samples, np.int16)).max() > 5000)
            if loud and began is None:
                began = sent
            if not loud and began is not None:
                start, end = clock.span(began, sent)
                yield Line(id=f"line-{number}", speaker=None, text="tone", start=start, end=end, settled=True)
                number += 1
                began = None
            clock.sent(piece)
            sent += 20


async def take_in(source: Source, hearing: Hearing, bus: Bus | None = None) -> list[Pattern]:
    bus = bus or Bus()
    with bus.subscribe(Pattern) as messages:
        with Saver(MEETING) as saver:
            await listen(source, hearing, saver, bus)
        bus.close()
        return [message async for message in messages]


def settled(messages: list[Pattern]) -> list[Line]:
    return [message.line for message in messages if isinstance(message, Heard) and message.line.settled]


def reached(messages: list[Pattern]) -> list[int]:
    return [message.at for message in messages if isinstance(message, SoundReached)]


@pytest.mark.parametrize(
    "lost", [[], [(6200, 7800)], [(0, 900), (4300, 4900), (6200, 7800)]], ids=["no gap", "a gap", "three gaps"]
)
async def test_a_cut_made_from_a_lines_times_has_that_line(lost: list[tuple[int, int]]) -> None:
    script = ScriptedHearing([said(number) for number in range(4)])
    for hearing in (script, Service(reconnect_at=2800)):
        messages = await take_in(Microphone(lost), hearing)
        lines = settled(messages)
        assert [line.id for line in lines] == ["line-0", "line-1", "line-2", "line-3"]
        for number, line in enumerate(lines):
            assert (line.start, line.end) == SAID[number]
            assert has_line(cut(MEETING, line.start, line.end), number, line.end - line.start)
        gaps = [(message.gap.start, message.gap.end) for message in messages if isinstance(message, SoundLost)]
        assert gaps == lost
        for start, end in lost:
            assert not any(cut(MEETING, start, end))
        sound_file(MEETING).unlink()


async def test_the_time_is_told_each_second_also_while_nobody_talks() -> None:
    assert reached(await take_in(Microphone(), ScriptedHearing([]))) == list(range(1000, 10_001, 1000))


async def test_kept_sound_that_catches_up_loses_nothing() -> None:
    messages = await take_in(Microphone(offline=(2000, 7000)), ScriptedHearing([said(1), said(2)]))
    assert reached(messages) == list(range(1000, 10_001, 1000))
    assert [line.text for line in settled(messages)] == ["ek do teen chaar"] * 2
    assert not any(isinstance(message, SoundLost) for message in messages)
    assert cut(MEETING, 0, LENGTH) == spoken()


async def test_the_time_jumps_over_lost_sound_and_never_goes_back() -> None:
    times = reached(await take_in(Microphone(lost=[(1500, 6420)]), ScriptedHearing([])))
    assert times == [1000, 6440, 7440, 8440, 9440]
    assert all(later - earlier >= 1000 for earlier, later in pairwise(times))


async def test_the_script_misses_what_was_lost() -> None:
    messages = await take_in(Microphone(lost=[(3400, 7000)]), ScriptedHearing([said(1), said(2), said(3)]))
    first, last = settled(messages)
    assert (first.id, first.text, first.start) == ("line-1", "ek do", SAID[1][0])
    assert first.end <= 3400
    assert last.id == "line-3"


async def test_after_a_stop_in_the_middle_the_sound_goes_on_at_its_place() -> None:
    script = ScriptedHearing([said(number) for number in range(4)])
    saver = Saver(MEETING)  # never closed, as after a kill
    async for piece in Microphone().pieces():
        if piece.at == 4400:
            break
        saver.save(piece)
    assert cut(MEETING, 0, 4400) == spoken()[: 4400 * 32]

    messages = await take_in(Microphone(reached=4400), script)
    assert reached(messages)[0] == 5400
    assert cut(MEETING, 0, LENGTH) == spoken()


async def test_nothing_is_kept_while_listening_is_paused() -> None:
    bus = Bus()

    class Paused(Microphone):
        async def pieces(self) -> AsyncGenerator[Piece]:
            async for piece in super().pieces():
                if piece.at in (2800, 7000):
                    bus.publish(PauseListening(request=str(piece.at), on=piece.at == 2800))
                    await asyncio.sleep(0.01)
                yield piece

    messages = await take_in(Paused(), ScriptedHearing([said(number) for number in range(4)]), bus)
    assert [line.id for line in settled(messages)] == ["line-0", "line-3"]
    assert not any(cut(MEETING, 2800, 7000))
    assert has_line(cut(MEETING, *SAID[3]), 3, 1300)
    assert reached(messages) == list(range(1000, 10_001, 1000))
    assert not any(isinstance(message, SoundLost) for message in messages)


async def test_hearing_that_gives_up_is_not_hidden() -> None:
    class GivesUp:
        fastest = math.inf

        async def hear(self, pieces: AsyncIterator[Piece]) -> AsyncGenerator[Line]:
            async for _ in pieces:
                return
            yield said(0)

    with pytest.raises(ExceptionGroup) as raised:
        await asyncio.wait_for(take_in(Recording(sound_of("corrected"), math.inf), GivesUp()), 10)
    assert "stopped before the sound" in str(raised.value.exceptions[0])


@pytest.mark.parametrize("version", VERSIONS)
async def test_the_dialogue_as_live_text_and_as_saved_sound(version: Version) -> None:
    messages = await take_in(Recording(sound_of(version), math.inf), ScriptedHearing(lines_of(version)))
    lines = settled(messages)
    assert lines == lines_of(version)
    assert [line.text for line in lines] == [line.text for line in dialogue(version).lines]
    for message in messages:
        if isinstance(message, Heard) and message.line.settled:
            assert 0 <= (message.at or 0) - message.line.end <= 500

    # A cut has the whole line: it's loud from its first moment to its last, and it's quiet on both sides.
    for line in lines:
        begins, ends = (cut(MEETING, at, at + 60) for at in (line.start, line.end - 60))
        before, after = cut(MEETING, line.start - 100, line.start - 5), cut(MEETING, line.end + 10, line.end + 100)
        assert min(loudness(begins), loudness(ends)) > 3 * max(loudness(before), loudness(after))


def loudness(samples: bytes) -> float:
    return float(np.sqrt(np.mean(np.frombuffer(samples, np.int16).astype(float) ** 2)))


async def test_live_text_comes_word_by_word() -> None:
    messages = await take_in(Microphone(), ScriptedHearing([said(0)]))
    heard = [message.line for message in messages if isinstance(message, Heard)]
    assert [line.text for line in heard] == ["ek", "ek do", "ek do teen", "ek do teen chaar", "ek do teen chaar"]
    assert [line.settled for line in heard] == [False, False, False, False, True]
