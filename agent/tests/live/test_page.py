"""The site's sound code in Chrome, with the test dialogue as what its microphone hears.

`BUILDBERRY_LIVE_LONG=1` adds the runs that take minutes: the whole dialogue, and a cut of 90 seconds.
"""

import asyncio
import base64
import os
import wave
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import numpy.typing as npt
import pytest

from buildberry.contracts.events import Gap, Heard, Line, Meeting, SoundHealth, SoundLost
from buildberry.contracts.inside import MeetingEnded, SoundReached
from buildberry.contracts.sound import MICROPHONE_RATE, VOICE_RATE
from buildberry.hearing.base import Hearing
from buildberry.hearing.dialogue import lines_of, sound_of
from buildberry.hearing.script import SETTLES_AFTER, ScriptedHearing
from buildberry.sound.recording import _pieces_of
from buildberry.sound.saver import cut

if TYPE_CHECKING:
    from .conftest import OpenChrome, Program

type Samples = npt.NDArray[np.float64]
type StartProgram = Callable[[Callable[[Meeting], Hearing]], "Program"]

long = pytest.mark.skipif("BUILDBERRY_LIVE_LONG" not in os.environ, reason="it takes minutes")

SPOKEN = lines_of("corrected")
MS = MICROPHONE_RATE // 1000


def script(_: Meeting) -> Hearing:
    return ScriptedHearing(SPOKEN)


def samples(raw: bytes) -> Samples:
    return np.frombuffer(raw, np.int16).astype(float)


@pytest.fixture(scope="session")
def dialogue() -> Samples:
    return samples(b"".join(_pieces_of(sound_of("corrected"))))


@pytest.fixture(scope="session")
def says(dialogue: Samples, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The dialogue as Chrome's made-up microphone takes it."""
    path = tmp_path_factory.mktemp("says") / "dialogue.wav"
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(MICROPHONE_RATE)
        file.writeframes(dialogue.astype(np.int16).tobytes())
    return path


def found_at(part: Samples, whole: Samples) -> tuple[int, float]:
    """Where in `whole` this part is, in samples, and how alike they are there: 1 is the same."""
    size = len(part) + len(whole)
    alike = np.fft.irfft(np.fft.rfft(whole, size) * np.conj(np.fft.rfft(part, size)), size)[: len(whole) - len(part)]
    energy = np.concatenate([[0.0], np.cumsum(whole**2)])
    strength = np.sqrt((energy[len(part) :] - energy[: -len(part)])[: len(alike)] * np.sum(part**2)) + 1.0
    best = int(np.argmax(alike / strength))
    return best, float(alike[best] / strength[best])


class Given:
    """What the microphone gave to the page, from when it was opened."""

    def __init__(self, text: str) -> None:
        # The noting may begin a few milliseconds after the site's code, and nobody speaks that early.
        before = np.zeros(20 * MS, np.int16)
        self._samples = np.concatenate([before, np.frombuffer(base64.b64decode(text), np.int16)])
        self._began: int | None = None
        """Where in it the meeting begins."""

    def check_saved(self, meeting: str, start: int, end: int) -> None:
        """The saved sound from `start` to `end` is this, sample for sample: whole, once, in order and at its time."""
        saved = np.frombuffer(cut(meeting, start, end), np.int16)
        assert len(saved) == (end - start) * MS
        if self._began is None:
            loud = int(np.argmax(np.abs(saved) > 1000))
            second = saved[loud : loud + 1000 * MS]
            place, _ = found_at(second.astype(float), self._samples.astype(float))
            self._began = place - loud - start * MS
        assert self._began >= 0
        given = self._samples[self._began + start * MS :][: len(saved)]
        assert len(given) == len(saved)
        wrong = np.flatnonzero(given != saved)
        assert not len(wrong), f"{len(wrong)} samples are others, the first at {start + wrong[0] // MS} ms"


def how_late(meeting: str, dialogue: Samples, end: int) -> float:
    """How many milliseconds after the dialogue's own time it was saved. It's the same for all of it, within 40 ms.

    When the computer is busy, Chrome's made-up microphone gives 10 ms of silence and goes on after that. So the second
    it's in isn't like the dialogue's, and what follows is later.
    """
    saved = samples(cut(meeting, 0, end))
    late, others = [], 0
    for at in range(0, end - 999, 500):
        second = saved[at * MS :][: 1000 * MS]
        if np.sqrt(np.mean(second**2)) > 300:
            begins = max(at * MS - 8000, 0)
            place, alike = found_at(second, dialogue[begins : begins + len(second) + 16000])
            if alike > 0.98:
                late.append((at * MS - begins - place) / MS)
            else:
                others += 1
    assert len(late) > others
    print(f"the microphone was silent for {max(late) - min(late):.0f} ms in between")
    assert max(late) - min(late) <= 40, late
    return max(late)


async def hear_until(program: "Program", at: int) -> tuple[list[Line], list[Gap]]:
    """The settled lines and the gaps until the meeting's sound has reached this time."""
    heard: list[Line] = []
    lost: list[Gap] = []
    async with asyncio.timeout(at / 1000 + 60):
        async for message in program.said:
            match message:
                case Heard(line=line) if line.settled:
                    heard.append(line)
                case SoundLost(gap=gap):
                    lost.append(gap)
                case SoundReached() if message.at >= at:
                    break
    return heard, lost


def said_by(at: int) -> list[Line]:
    return [line for line in SPOKEN if line.end + SETTLES_AFTER <= at - 1000]


@pytest.mark.parametrize("length", [13_000, pytest.param(159_000, marks=long)])
async def test_the_dialogue_arrives_whole(
    length: int, start_program: StartProgram, open_chrome: "OpenChrome", says: Path, dialogue: Samples
) -> None:
    async with start_program(script) as program:
        page = await open_chrome(program.address, says)
        meeting = await program.start_meeting()
        assert await page.run("sound.open()") is True
        assert await page.run("wanted.echoCancellation") is True
        heard, lost = await hear_until(program, length)
        assert await page.run("sound.level()") > 0
        await program.ask("end_meeting")
        ended = await program.until(MeetingEnded)
        await page.until("sound.now().state === 'closed'")
        assert await page.run("sound.now().problem.because") == "meeting_ended"
        given = Given(await page.run("givenAsText()"))
    assert not lost
    assert heard[: len(said_by(length))] == said_by(length)
    given.check_saved(meeting.id, 0, length)
    late = how_late(meeting.id, dialogue, length)
    print(f"the sound is {late:.1f} ms late")
    assert abs(late) < 100
    assert (ended.meeting.length or 0) >= length


async def test_a_short_cut_loses_nothing(
    start_program: StartProgram, open_chrome: "OpenChrome", says: Path, dialogue: Samples
) -> None:
    async with start_program(script) as program:
        page = await open_chrome(program.address, says)
        meeting = await program.start_meeting()
        await page.run("sound.open()")
        before, lost = await hear_until(program, 6000)
        play = program.sound.play()
        play.send(tone(1.0))
        play.finish()
        await asyncio.sleep(0.3)

        program.line.cut()
        began = asyncio.get_running_loop().time()
        down = await program.until(SoundHealth, lambda sound: sound.state == "reconnecting")
        assert down.level == 0
        await page.until("sound.now().state === 'reconnecting'")
        await asyncio.sleep(began + 5 - asyncio.get_running_loop().time())
        assert program.sound.health().behind >= 4000
        program.line.mend()
        mended = asyncio.get_running_loop().time()
        await program.until(SoundHealth, lambda sound: sound.state == "connected")
        print(f"it caught up {asyncio.get_running_loop().time() - mended:.2f} s after the line came back")

        # The play went on while the line was down, and the program hears of it now.
        async with asyncio.timeout(5):
            played = await play.done()
        assert (played.state, played.heard_ms) == ("finished", 1000)
        after, lost_after = await hear_until(program, 14_000)
        await program.ask("end_meeting")
        given = Given(await page.run("givenAsText()"))
    assert not lost + lost_after
    given.check_saved(meeting.id, 0, 14_000)
    how_late(meeting.id, dialogue, 14_000)
    across = next(line for line in SPOKEN if line.start < 6000 and line.end > 11_000)
    assert {line.id for line in before + after} >= {line.id for line in said_by(14_000)} - {across.id}


@long
async def test_a_long_cut_leaves_one_gap(start_program: StartProgram, open_chrome: "OpenChrome", says: Path) -> None:
    async with start_program(script) as program:
        page = await open_chrome(program.address, says)
        meeting = await program.start_meeting()
        await page.run("sound.open()")
        _, lost = await hear_until(program, 10_000)
        program.line.cut()
        await asyncio.sleep(90)
        assert program.sound.health().behind == 60_000
        program.line.mend()
        _, lost_after = await hear_until(program, 115_000)
        await program.ask("end_meeting")
        given = Given(await page.run("givenAsText()"))
    (gap,) = lost + lost_after
    print(f"lost from {gap.start} to {gap.end}")
    assert 10_000 <= gap.start < 12_000
    assert 24_000 < gap.end - gap.start < 34_000
    given.check_saved(meeting.id, 0, gap.start)
    given.check_saved(meeting.id, gap.end, 115_000)
    assert not any(cut(meeting.id, gap.start, gap.end))


async def test_a_second_page_takes_the_microphone_over(
    start_program: StartProgram, open_chrome: "OpenChrome", says: Path
) -> None:
    async with start_program(script) as program:
        first, second = await open_chrome(program.address, says), await open_chrome(program.address, says)
        await first.run("page = 'page-first'")
        await second.run("page = 'page-second'")
        await program.start_meeting()
        assert await first.run("sound.open()") is True
        _, lost = await hear_until(program, 2000)
        assert await second.run("sound.open()") is False
        assert await second.run("sound.now().problem.because") == "in_use"
        assert program.sound.health().microphone == "page-first"

        assert await second.run("sound.open({ takeOver: true })") is True
        await first.until("sound.now().problem?.because === 'taken_over'")
        assert await first.run("sound.now().state") == "closed"
        assert program.sound.health().microphone == "page-second"
        _, lost_after = await hear_until(program, 4000)
        assert not lost + lost_after
        await program.ask("end_meeting")


async def test_a_microphone_can_be_unplugged_and_put_back(
    start_program: StartProgram, open_chrome: "OpenChrome", says: Path
) -> None:
    async with start_program(script) as program:
        page = await open_chrome(program.address, says)
        await program.start_meeting()
        await page.run("sound.open()")
        await hear_until(program, 2000)
        await page.run("plug(false)")
        await page.until("sound.now().state === 'unplugged'")
        assert await page.run("sound.now().problem.because") == "missing"
        await asyncio.sleep(2)
        await page.run("plug(true)")
        await page.until("sound.now().state === 'open'")
        _, (gap,) = await hear_until(program, 6000)
        assert 1800 < gap.end - gap.start < 4000
        await program.ask("end_meeting")
        assert (await program.until(MeetingEnded)).meeting.length


def tone(seconds: float) -> bytes:
    time = np.arange(int(VOICE_RATE * seconds)) / VOICE_RATE
    wave: bytes = (np.sin(2 * np.pi * 440 * time) * 16_000).astype(np.int16).tobytes()
    return wave


async def test_the_page_plays_and_says_what_was_heard(
    start_program: StartProgram, open_chrome: "OpenChrome", says: Path
) -> None:
    async with start_program(script) as program:
        page = await open_chrome(program.address, says)
        assert (await program.sound.play("answer-nobody").done()).state == "stopped"
        assert await page.run("sound.open()") is True

        whole, next_one = program.sound.play(), None
        whole.send(tone(1.01)[:4321])
        whole.send(tone(1.01)[4321:])
        whole.finish()
        next_one = program.sound.play("answer-1")
        next_one.send(tone(5))
        async with asyncio.timeout(10):
            played = await whole.done()
        assert (played.state, played.heard_ms) == ("finished", 1020), "the last piece is filled up"

        await page.until("sound.now().playing?.heardMs > 600")
        assert await page.run("sound.now().playing.answer") == "answer-1"
        assert await page.run("loud()") > 0.4
        began = asyncio.get_running_loop().time()
        next_one.stop()
        async with asyncio.timeout(10):
            played = await next_one.done()
        took = asyncio.get_running_loop().time() - began
        assert await page.run("new Promise((then) => setTimeout(then, 100)).then(loud)") == 0
        print(f"silent after {took * 1000:.0f} ms")
        assert played.state == "stopped"
        assert 600 < played.heard_ms < 2000
        assert took < 0.5
        assert await page.run("sound.now().playing") is None
        await page.run("sound.close()")
        await program.until(SoundHealth, lambda sound: sound.state == "off")
