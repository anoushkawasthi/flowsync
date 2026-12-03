"""The bridge between a Google Meet call and the program, with made-up sound devices and the real program."""

import asyncio
import json
import threading
import time
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import pytest

from buildberry.contracts.events import Gap, Meeting, ServiceHealth, SoundHealth, SoundLost
from buildberry.contracts.inside import MeetingEnded, SoundReached
from buildberry.contracts.sound import MICROPHONE_BYTES, PIECE_MS, VOICE_BYTES, Played
from buildberry.hearing.base import Hearing
from buildberry.hearing.script import ScriptedHearing
from buildberry.sound.bridge import Bridge
from buildberry.sound.mouth import Mouth
from buildberry.sound.pulse import DeviceError
from buildberry.sound.saver import cut

if TYPE_CHECKING:
    from .conftest import Program

type StartProgram = Callable[[Callable[[Meeting], Hearing]], "Program"]

PIECE = PIECE_MS / 1000


class Call:
    """What the browser beside the bridge does with sound. Each 20 ms that it plays is a number of its own."""

    def __init__(self) -> None:
        self.began = time.monotonic()
        self.works = True
        self.heard: list[bytes] = []
        """What came out of the speaker, piece by piece."""

    def at(self, number: int) -> bytes:
        return np.full(MICROPHONE_BYTES // 2, number % 30_000 + 1, np.int16).tobytes()


class Ears:
    def __init__(self, call: Call) -> None:
        self.call = call
        self.check()
        self.next = int((time.monotonic() - call.began) / PIECE)

    def check(self) -> None:
        if not self.call.works:
            raise DeviceError("it's gone")

    def read(self) -> bytes:
        self.next += 1
        time.sleep(max(self.call.began + self.next * PIECE - time.monotonic(), 0))
        self.check()
        return self.call.at(self.next - 1)

    def close(self) -> None:
        pass


class Speaker:
    """Plays a piece every 20 ms, and has room for three."""

    def __init__(self, call: Call) -> None:
        self.call = call
        self.has: list[bytes] = []
        self.since = time.monotonic()

    def _play(self) -> None:
        now = time.monotonic()
        while self.has and now - self.since >= PIECE:
            self.call.heard.append(self.has.pop(0))
            self.since += PIECE
        if not self.has:
            self.since = now

    def write(self, samples: bytes) -> None:
        self._play()
        while len(self.has) >= 3:
            time.sleep(0.002)
            self._play()
        if not self.call.works:
            raise DeviceError("it's gone")
        self.has.append(samples)

    def waiting_ms(self) -> int:
        self._play()
        return len(self.has) * PIECE_MS

    def drop(self) -> None:
        self._play()
        self.has.clear()

    def close(self) -> None:
        pass


@pytest.fixture
def call() -> Iterator[Call]:
    yield Call()


@asynccontextmanager
async def bridge_to(address: str, call: Call, folder: Path) -> AsyncIterator[Bridge]:
    """A bridge that's stopped as the container stops it: without a word."""
    bridge = Bridge(address, lambda: Ears(call), lambda: Speaker(call), folder / "stream.json", folder / "status.json")
    running = asyncio.create_task(bridge.run())
    try:
        yield bridge
    finally:
        running.cancel()
        await asyncio.gather(running, return_exceptions=True)


@asynccontextmanager
async def program_with_room(start_program: StartProgram) -> "AsyncIterator[Program]":
    """The program says that the room is there, as it does when it finds one."""
    async with start_program(lambda _: ScriptedHearing(())) as program:
        async with asyncio.timeout(10):
            while not program.services():  # noqa: ASYNC110
                await asyncio.sleep(0.02)
        program.bus.publish(ServiceHealth(name="room", label="Meeting room", state="ok", note=""))
        yield program


def numbers(meeting: Meeting, start: int, end: int) -> list[int]:
    """Which piece of the call's sound is at each place of the saved sound. 0 is silence."""
    sound = np.frombuffer(cut(meeting.id, start, end), np.int16).reshape(-1, MICROPHONE_BYTES // 2)
    assert (sound == sound[:, :1]).all()
    return [int(piece[0]) for piece in sound]


def in_a_row(found: list[int]) -> bool:
    return bool(found) and found == list(range(found[0], found[0] + len(found)))


async def reach(program: "Program", at: int) -> None:
    await program.until(SoundReached, lambda reached: reached.at >= at)


async def test_it_takes_part_in_each_call_by_itself(start_program: StartProgram, call: Call, tmp_path: Path) -> None:
    async with program_with_room(start_program) as program, bridge_to(program.address, call, tmp_path) as bridge:
        await asyncio.sleep(0.3)
        assert program.sound.health().state == "off"
        for _ in range(2):
            meeting = await program.start_meeting("meet")
            health = await program.until(SoundHealth, lambda health: health.state == "connected")
            assert health.microphone is None
            assert program.sound.from_call
            await reach(program, 1000)
            await program.ask("end_meeting")
            await program.until(MeetingEnded)
            assert in_a_row(numbers(meeting, 0, 1000))
            await program.until(SoundHealth, lambda health: health.state == "off")
        status = json.loads((tmp_path / "status.json").read_text())
        assert status["program"] is True
        await asyncio.sleep(0.2)
        assert not (tmp_path / "stream.json").exists()
        assert bridge._status.sound is False


async def test_it_leaves_the_table_alone(start_program: StartProgram, call: Call, tmp_path: Path) -> None:
    async with program_with_room(start_program) as program, bridge_to(program.address, call, tmp_path):
        await program.start_meeting("table")
        await asyncio.sleep(0.5)
        assert program.sound.health().state == "off"


async def test_a_lost_connection_loses_no_sound(start_program: StartProgram, call: Call, tmp_path: Path) -> None:
    async with program_with_room(start_program) as program, bridge_to(program.address, call, tmp_path):
        meeting = await program.start_meeting("meet")
        await reach(program, 1000)
        program.line.cut()
        await asyncio.sleep(5)
        assert program.sound.health().state == "reconnecting"
        program.line.mend()
        await reach(program, 6000)
        assert in_a_row(numbers(meeting, 0, 6000))


async def test_started_again_in_the_middle_it_goes_on_with_a_marked_gap(
    start_program: StartProgram, call: Call, tmp_path: Path
) -> None:
    async with program_with_room(start_program) as program:
        async with bridge_to(program.address, call, tmp_path):
            meeting = await program.start_meeting("meet")
            await reach(program, 1000)
        await asyncio.sleep(1.5)
        async with bridge_to(program.address, call, tmp_path):
            gap: Gap = (await program.until(SoundLost)).gap
            await reach(program, gap.end + 1000)
        assert 1400 < gap.end - gap.start < 2600
        before, after = numbers(meeting, 0, gap.start), numbers(meeting, gap.end, gap.end + 1000)
        assert in_a_row(before)
        assert in_a_row(after)
        # What's said after the gap is at the time when it was said.
        assert abs((after[0] - before[0]) * PIECE_MS - gap.end) <= 60


async def test_a_device_that_was_gone_is_a_gap_too(start_program: StartProgram, call: Call, tmp_path: Path) -> None:
    async with program_with_room(start_program) as program, bridge_to(program.address, call, tmp_path):
        await program.start_meeting("meet")
        await reach(program, 1000)
        call.works = False
        await asyncio.sleep(1)
        call.works = True
        gap = (await program.until(SoundLost)).gap
        assert 800 < gap.end - gap.start < 2000


async def test_the_agent_speaks_into_the_call(start_program: StartProgram, call: Call, tmp_path: Path) -> None:
    pieces = [np.full(VOICE_BYTES // 2, number, np.int16).tobytes() for number in range(1, 51)]
    async with program_with_room(start_program) as program, bridge_to(program.address, call, tmp_path):
        await program.start_meeting("meet")
        await reach(program, 1000)
        play = program.sound.play()
        play.send(b"".join(pieces))
        play.finish()
        done = await asyncio.wait_for(play.done(), 5)
        assert (done.state, done.heard_ms) == ("finished", 1000)
        assert [piece for piece in call.heard if any(piece)] == pieces

        call.heard.clear()
        play = program.sound.play()
        play.send(b"".join(pieces))
        await asyncio.sleep(0.4)
        play.stop()
        done = await asyncio.wait_for(play.done(), 1)
        assert done.state == "stopped"
        assert 200 < done.heard_ms < 600
        assert len([piece for piece in call.heard if any(piece)]) * PIECE_MS == done.heard_ms


async def test_a_page_can_take_the_microphone_and_give_it_back(
    start_program: StartProgram, call: Call, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from websockets.asyncio.client import connect

    monkeypatch.setattr("buildberry.sound.bridge.REFUSED_SECONDS", 0.2)
    hello = {"type": "sound_hello", "stream": "page", "source": "page", "page": "page-a"}
    async with program_with_room(start_program) as program, connect(f"ws://127.0.0.1:{program.port}/api/sound") as page:
        await page.send(json.dumps({**hello, "take_over": False}))
        await page.recv()
        async with bridge_to(program.address, call, tmp_path) as bridge:
            await program.start_meeting("meet")
            await program.until(SoundHealth, lambda health: health.state == "connected" and not health.microphone)
            async with connect(f"ws://127.0.0.1:{program.port}/api/sound") as taker:
                await taker.send(json.dumps({**hello, "stream": "other", "take_over": True}))
                await program.until(SoundHealth, lambda health: health.microphone == "page-a")
                await asyncio.sleep(0.6)
                assert program.sound.health().microphone == "page-a"
                assert "page" in bridge._status.problem
                await taker.send(json.dumps({"type": "sound_end"}))
                await program.until(SoundHealth, lambda health: health.state == "connected" and not health.microphone)
            await asyncio.sleep(0.1)
            assert bridge._status.problem == ""


def test_a_play_is_heard_also_after_the_speaker_was_gone() -> None:
    call = Call()
    told: list[Played] = []
    over = threading.Event()

    def tell(played: Played) -> None:
        told.append(played)
        if played.state != "playing":
            over.set()

    pieces = [np.full(VOICE_BYTES // 2, number, np.int16).tobytes() for number in range(1, 26)]
    mouth = Mouth(lambda: Speaker(call), tell)
    mouth.start()
    mouth.play("play-a")
    for piece in pieces:
        mouth.piece(piece)
    mouth.all("play-a")
    time.sleep(0.2)
    call.works = False
    time.sleep(0.1)
    call.works = True
    assert over.wait(5)
    assert (told[-1].state, told[-1].heard_ms) == ("finished", 500)
    heard = [piece for piece in call.heard if any(piece)]
    assert list(dict.fromkeys(heard)) == pieces
    assert len(heard) - len(pieces) <= 3  # what the device had when it went may be heard twice
    # It still answers for a play that's over, and for one that never arrived.
    mouth.stop("play-a")
    assert told[-1].heard_ms == 500
    mouth.stop("play-b")
    assert told[-1] == Played(play="play-b", heard_ms=0, state="stopped")
    mouth.close()
