"""A pretend call in the real meeting room: Chrome, the sound devices, the bridge, and the real program.

It builds and starts the room's container, so it only runs when it's asked to:

    BUILDBERRY_CALL=1            the whole dialogue, the agent's voice, restarts, the kept profile, and a spoken answer
    BUILDBERRY_CALL_MINUTES=60   a long call too, and what it took of the server

`pytest -s` prints the numbers.
"""

import asyncio
import io
import json
import math
import os
import subprocess
import sys
import wave
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Iterable
from contextlib import asynccontextmanager
from functools import partial
from http import HTTPStatus
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import numpy.typing as npt
import pytest
import soxr
from websockets.asyncio.server import ServerConnection, serve
from websockets.datastructures import Headers
from websockets.http11 import Request, Response

from buildberry.brand import brand
from buildberry.called import part as called
from buildberry.claude.pretend import Reply, Server
from buildberry.contracts.events import (
    AgentChanged,
    Answer,
    AnswerGiven,
    Heard,
    Line,
    Meeting,
    SoundLost,
    StopSpeaking,
)
from buildberry.contracts.inside import SoundReached
from buildberry.contracts.sound import MICROPHONE_RATE, VOICE_RATE
from buildberry.discover import Part
from buildberry.hearing.base import Hearing
from buildberry.hearing.dialogue import lines_of, sound_of
from buildberry.hearing.script import SETTLES_AFTER, ScriptedHearing
from buildberry.places import AGENT, REPO
from buildberry.sound.clock import Piece
from buildberry.sound.recording import _pieces_of
from buildberry.sound.saver import cut
from buildberry.voice import part as speaking

from .conftest import free_port

if TYPE_CHECKING:
    from .conftest import Program

type Samples = npt.NDArray[np.float64]
type StartProgram = Callable[..., "Program"]

pytestmark = pytest.mark.skipif("BUILDBERRY_CALL" not in os.environ, reason="BUILDBERRY_CALL isn't set")

HERE = Path(__file__).parent
MS = MICROPHONE_RATE // 1000
SPOKEN = lines_of("corrected")
LOUD = 300
"""As an average over a piece. The call is silent before the first word."""
HEARD = -45
"""In decibels, as in the pretend room. The people in the dialogue speak at about -20."""
MOST_LATE = 500
"""In milliseconds, from the other person's mouth to the saved sound. A part of it is the call's own delay."""


def samples(raw: bytes) -> Samples:
    return np.frombuffer(raw, np.int16).astype(float)


DIALOGUE = samples(b"".join(_pieces_of(sound_of("corrected"))))


def level(sound: Samples) -> float:
    """In decibels, where 0 is as loud as it gets."""
    return 20 * math.log10(float(np.sqrt(np.mean(sound**2))) / 32768 + 1e-6)


def is_loud(sound: Samples) -> bool:
    return bool(np.sqrt(np.mean(sound**2)) > LOUD)


def first_loud(sound: Samples) -> int:
    """In milliseconds, to the piece."""
    return next(at // MS for at in range(0, len(sound), 20 * MS) if is_loud(sound[at : at + 20 * MS]))


def find(part: Samples, whole: Samples) -> tuple[float, float]:
    """Where in `whole` this part is, in milliseconds, and how alike they are there: 1 is the same."""
    size = len(part) + len(whole)
    places = len(whole) - len(part) + 1
    alike = np.fft.irfft(np.fft.rfft(whole, size) * np.conj(np.fft.rfft(part, size)), size)[:places]
    energy = np.concatenate([[0.0], np.cumsum(whole**2)])
    strength = np.sqrt((energy[len(part) :] - energy[: -len(part)]) * np.sum(part**2)) + 1.0
    best = int(np.argmax(np.abs(alike) / strength))
    return best / MS, float(abs(alike[best]) / strength[best])


class HearsTheDialogue:
    """Knows what's said in the dialogue, and waits for its first word."""

    fastest = math.inf

    async def hear(self, pieces: AsyncIterator[Piece]) -> AsyncGenerator[Line]:
        async for piece in pieces:
            if is_loud(samples(piece.samples)):
                later = piece.at - first_loud(DIALOGUE)
                move = [one.model_copy(update={"start": one.start + later, "end": one.end + later}) for one in SPOKEN]
                async for line in ScriptedHearing(move).hear(pieces):
                    yield line


class HearsTurns:
    """Takes each time that somebody is loud for the next of these texts. One too many is the agent hearing itself."""

    fastest = math.inf
    QUIET_MS = 1500
    """After this long without a word, the next one begins a new line."""

    def __init__(self, *texts: str) -> None:
        self._texts = list(texts)
        self.heard = 0

    async def hear(self, pieces: AsyncIterator[Piece]) -> AsyncGenerator[Line]:
        last = -self.QUIET_MS
        line: Line | None = None
        async for piece in pieces:
            if is_loud(samples(piece.samples)):
                if line is None and piece.at >= last + self.QUIET_MS:
                    text = self._texts[self.heard] if self.heard < len(self._texts) else "Yeh kisi ne nahi bola."
                    self.heard += 1
                    line = Line(
                        id=f"line-turn-{self.heard}",
                        speaker="speaker-1",
                        text=text,
                        start=piece.at,
                        end=piece.at + 600,
                        settled=False,
                    )
                last = piece.end
            if line and piece.end >= line.end:
                yield line
                yield line.model_copy(update={"settled": True})
                line = None


class SpeaksTheDialogue:
    """In place of the paid voice: whatever the text is, it goes on with the dialogue, 70 ms for each letter."""

    LETTER_MS = 70

    def __init__(self) -> None:
        self._at = 60_000
        self.said: list[Samples] = []

    async def stay_ready(self) -> None:
        pass

    async def say(self, text: str) -> AsyncGenerator[bytes]:
        part = DIALOGUE[self._at * MS :][: len(text) * self.LETTER_MS * MS]
        self._at += len(text) * self.LETTER_MS
        self.said.append(part)
        yield soxr.resample(part, MICROPHONE_RATE, VOICE_RATE).astype(np.int16).tobytes()


class Call:
    """The pretend call, and the person on the other side of it."""

    def __init__(self) -> None:
        self.port = free_port()
        self.visits = 0
        self.delays: list[float] = []
        """How many milliseconds WebRTC itself held the sound back in each second, to even out how it arrives."""
        self.here = asyncio.Event()
        self.heard = bytearray()
        """What the person hears."""
        self._page: ServerConnection | None = None
        file = io.BytesIO()
        with wave.open(file, "wb") as written:
            written.setparams((1, 2, MICROPHONE_RATE, 0, "NONE", ""))
            written.writeframes(DIALOGUE.astype(np.int16).tobytes())
        self._files = {
            "/": ("text/html", (HERE / "call.html").read_bytes()),
            "/dialogue.wav": ("audio/wav", file.getvalue()),
        }

    def _file(self, _: ServerConnection, request: Request) -> Response | None:
        if request.path == "/test":
            return None
        kind, body = self._files.get(request.path, ("text/plain", b""))
        headers = Headers({"Content-Type": kind, "Content-Length": str(len(body)), "Connection": "close"})
        return Response(HTTPStatus.OK, "OK", headers, body)

    async def _test(self, page: ServerConnection) -> None:
        self._page = page
        async for message in page:
            if isinstance(message, bytes):
                self.heard += message
            else:
                told = json.loads(message)
                self.visits = told["visits"]
                self.delays += [told["delay"]] if "delay" in told else []
                self.here.set()
        self.here.clear()

    @asynccontextmanager
    async def open(self) -> AsyncIterator["Call"]:
        async with serve(self._test, "127.0.0.1", self.port, process_request=self._file, max_size=None):
            yield self

    async def say(self, **how: object) -> None:
        assert self._page
        await self._page.send(json.dumps({"say": how}))

    async def be_quiet(self) -> None:
        assert self._page
        await self._page.send(json.dumps({"say": None}))


class MeetingRoom:
    """The room, started and stopped with the product's own command."""

    def __init__(self, program: "Program", call: Call, data: Path, **more: str) -> None:
        self._program = program
        self._environment = os.environ | {
            "BUILDBERRY_DATA": str(data),
            "BUILDBERRY_HUB_PORT": str(program.port),
            "COMPOSE_PROJECT_NAME": os.environ.get("COMPOSE_PROJECT_NAME", "buildberry-test"),
            "COMPOSE_FILE": f"compose.yml:{HERE / 'call.yml'}",
            "PRETEND_CALL": str(HERE),
            "ROOM_OPENS": f"http://127.0.0.1:{call.port}/",
            **{name: "unused" for name in ("ROOM_PORT", "ROOM_PROGRAM", "ROOM_DATA")},
            **more,
        }

    async def do(self, what: str) -> None:
        await self._run(sys.executable, "-m", "buildberry.cli", "room", what, where=AGENT)

    async def inside(self, *command: str) -> str:
        return await self._run("docker", "compose", "exec", "-T", "room", *command, where=REPO / "deploy")

    async def _run(self, *command: str, where: Path) -> str:
        done = await asyncio.to_thread(
            subprocess.run, command, cwd=where, env=self._environment, capture_output=True, text=True, timeout=600
        )
        assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
        return done.stdout

    async def until_it_works(self, call: Call) -> None:
        async with asyncio.timeout(90):
            await call.here.wait()
            while {self._program.services()[name].state for name in ("room", "call")} != {"ok"}:  # noqa: ASYNC110
                await asyncio.sleep(0.2)


@asynccontextmanager
async def in_a_call(
    start_program: StartProgram, hearing: Callable[[Meeting], Hearing], data: Path, *more: Part
) -> AsyncIterator[tuple["Program", MeetingRoom, Call]]:
    async with start_program(hearing, *more) as program, Call().open() as call:
        room = MeetingRoom(program, call, data)
        await room.do("start")
        try:
            await room.until_it_works(call)
            # The call has been going for a while, as it has when a real meeting begins.
            await call.say()
            await asyncio.sleep(20)
            await call.be_quiet()
            yield program, room, call
        finally:
            await room.do("stop")


async def reach(program: "Program", at: int) -> None:
    await program.until(SoundReached, lambda reached: reached.at >= at, seconds=200)


def reached(program: "Program") -> int:
    """How far the sound has come, to the piece. `SoundReached` says it only once a second."""
    live = program.sound._live
    assert live
    return live._clock.reached


def lateness(meeting: Meeting, began: int, lines: Iterable[Line]) -> list[float]:
    """How many milliseconds each line is later in the saved sound than it was said.

    A call changes the pace a little to even out its own delay. So a line is looked for in short pieces.
    """
    late = []
    for line in lines:
        found = []
        for at in range(line.start, line.end - 499, 500):
            around = max(began + at - 1000, 0)
            place, alike = find(DIALOGUE[at * MS :][: 500 * MS], samples(cut(meeting.id, around, around + 3000)))
            found.append((alike, around + place - began - at))
        assert np.median([alike for alike, _ in found]) > 0.7, f"“{line.text}” isn't there: {found}"
        late.append(max(found)[1])
    return late


async def test_a_meeting_in_a_call(start_program: StartProgram, data: Path) -> None:
    async with in_a_call(start_program, lambda _: HearsTheDialogue(), data) as (program, room, call):
        # The call is heard, every line at its time.
        meeting = await program.start_meeting("meet")
        await reach(program, 1000)
        began = reached(program)
        await call.say()
        heard: list[tuple[int, Line]] = []
        async with asyncio.timeout(len(DIALOGUE) / MICROPHONE_RATE + 30):
            async for message in program.said:
                if isinstance(message, Heard) and message.line.settled:
                    assert message.at is not None
                    heard.append((message.at, message.line))
                assert not isinstance(message, SoundLost)
                if len(heard) == len(SPOKEN):
                    break
        late = lateness(meeting, began, SPOKEN)
        print(f"\n{len(SPOKEN)} lines arrived {min(late):.0f} to {max(late):.0f} ms after they were said, ", end="")
        print(f"and {np.median(late):.0f} ms as a rule. The call itself took {np.median(call.delays):.0f} ms of that.")
        assert 0 < min(late) <= max(late) < MOST_LATE
        assert [line.text for _, line in heard] == [line.text for line in SPOKEN]
        for (at, line), spoken in zip(heard, SPOKEN, strict=True):
            assert abs(line.start - began - spoken.start) < MOST_LATE
            assert at - line.end < SETTLES_AFTER + 100

        # The agent speaks while nobody else does. The call hears it, and the agent doesn't.
        await call.be_quiet()
        await asyncio.sleep(1)
        line = SPOKEN[1]
        said = DIALOGUE[60_000 * MS : 84_000 * MS]
        voice = soxr.resample(said, MICROPHONE_RATE, VOICE_RATE).astype(np.int16).tobytes()
        call.heard.clear()
        start = reached(program)
        play = program.sound.play()
        play.send(voice)
        play.finish()
        done = await asyncio.wait_for(play.done(), 40)
        assert (done.state, done.heard_ms) == ("finished", 24_000)
        await reach(program, start + 25_000)
        there = samples(bytes(call.heard))
        pieces = [find(said[at * MS : (at + 2000) * MS], there) for at in range(2000, 22_000, 4000)]
        alike = [how for _, how in pieces]
        print(f"The call hears the agent, {min(alike):.2f} to {max(alike):.2f} alike.")
        assert min(alike) > 0.8
        back = samples(cut(meeting.id, start, start + 24_000))
        through = 100 * np.mean([level(part) > HEARD for part in np.split(back, len(back) // (20 * MS))])
        print(
            f"While it speaks, the agent hears {level(back):.0f} dB. {through:.1f} % of the sound is above {HEARD} dB."
        )
        assert through == 0

        # Both speak at once, and the agent still hears only the other person.
        await asyncio.sleep(1)  # comparing the sounds held up the program, which is in the same process
        start = reached(program)
        play = program.sound.play()
        play.send(voice)
        await call.say(**{"from": line.start})
        await reach(program, start + line.end - line.start + 3000)
        assert lateness(meeting, start - line.start, [line])[0] < MOST_LATE
        both = samples(cut(meeting.id, start, start + line.end - line.start + 2000))
        own = max(find(said[at * MS : (at + 1000) * MS], both)[1] for at in range(0, line.end - line.start, 1000))
        print(f"With both speaking, the other person arrives, and nothing in it is more than {own:.2f} like the agent.")
        assert own < 0.6
        play.stop()
        assert (await asyncio.wait_for(play.done(), 2)).state == "stopped"
        await asyncio.sleep(1)
        await call.be_quiet()
        call.heard.clear()
        await asyncio.sleep(1)
        assert level(samples(bytes(call.heard))) < HEARD

        # The bridge is started again in the middle of a line.
        began = reached(program)
        await call.say()
        await reach(program, began + 12_000)
        await room.inside("pkill", "-f", "buildberry.cli bridge")
        gap = (await program.until(SoundLost)).gap
        await reach(program, began + 30_000)
        print(f"Without the bridge, {gap.end - gap.start} ms were lost.")
        before = [one for one in SPOKEN if began + one.end + 500 < gap.start]
        after = [one for one in SPOKEN if gap.end < began + one.start and one.end + 2000 < 30_000]
        assert before and after
        assert max(lateness(meeting, began, before + after)) < MOST_LATE

        # The whole room is started again. The browser opens the call again by itself.
        lost = asyncio.create_task(program.until(SoundLost, seconds=120))
        await room.do("restart")
        await room.until_it_works(call)
        gap = (await lost).gap
        print(f"Without the room, {(gap.end - gap.start) / 1000:.0f} s were lost.")
        assert call.visits == 2
        began = reached(program)
        await call.say()
        await reach(program, began + 20_000)
        late = lateness(meeting, began, [one for one in SPOKEN if one.end < 15_000])
        print(f"After that, lines arrived {max(late):.0f} ms after they were said.")
        assert max(late) < MOST_LATE
        await program.ask("end_meeting")

        # It's stopped and started, and Chrome still knows what it knew.
        await room.do("stop")
        call.here.clear()
        await room.do("start")
        await room.until_it_works(call)
        assert call.visits == 3


async def test_it_answers_in_a_call_and_is_stopped(start_program: StartProgram, data: Path) -> None:
    """The agent and its voice are the real ones. Claude, the voice's sound and what's heard are made up."""
    name = brand().agent.name
    hearing = HearsTurns(f"{name}, Redis kyun reject kiya tha?", f"{name}, aur Postgres kyun liya?", "Ruko.")
    short = "Ek extra server chalana padta, isliye Redis nahi liya."
    long = (
        "Postgres pehle se chal raha hai, team usko jaanti hai, uska backup bhi roz hota hai, " * 2
        + "isliye wahi liya."
    )
    claude = Server([Reply((f"records: none\n{answer}",)) for answer in (short, long)])
    voice = SpeaksTheDialogue()
    parts = (
        Part("called", partial(called.run, make_claude=claude.claude), called.FEATURES),
        Part("voice", partial(speaking.run, make_speech=lambda *_: voice), speaking.FEATURES),
    )

    async def speak_up(call: Call, seconds: float = 0.8) -> None:
        await call.say(**{"from": SPOKEN[1].start})
        await asyncio.sleep(seconds)
        await call.be_quiet()

    async def voice_is(program: "Program", *states: str) -> Answer:
        return (await program.until(AnswerGiven, lambda given: given.answer.voice in states, seconds=40)).answer

    async with in_a_call(start_program, lambda _: hearing, data, *parts) as (program, _, call):
        meeting = await program.start_meeting("meet")
        await reach(program, 2000)

        # A whole answer comes out of the room's microphone, and into the call.
        voice.said.clear()  # the sentences for when an answer takes long
        call.heard.clear()
        await speak_up(call)
        await program.until(AgentChanged, lambda agent: agent.state == "speaking")
        start = reached(program)
        answer = await voice_is(program, "finished", "cut_off", "off")
        assert (answer.voice, answer.said) == ("finished", short)
        await asyncio.sleep(1)
        there = samples(bytes(call.heard))
        own = np.concatenate(voice.said)
        alike = min(find(own[at * MS : (at + 1000) * MS], there)[1] for at in (500, 1500, 2500))
        assert alike > 0.8
        back = level(samples(cut(meeting.id, start + 1000, reached(program) - 500)))
        print(f"\nThe call hears the answer, at least {alike:.2f} alike. The agent hears {back:.0f} dB meanwhile.")
        assert back < HEARD
        assert hearing.heard == 1

        # “Ruko” ends the next one in the middle, also in the call.
        await speak_up(call)
        await program.until(AgentChanged, lambda agent: agent.state == "speaking")
        await asyncio.sleep(4)
        asked = asyncio.get_running_loop().time()
        stopped = asyncio.create_task(program.until(StopSpeaking))
        await speak_up(call)
        await stopped
        answer = await voice_is(program, "finished", "cut_off", "off")
        took = asyncio.get_running_loop().time() - asked
        await asyncio.sleep(0.5)
        call.heard.clear()
        await asyncio.sleep(2)
        quiet = level(samples(bytes(call.heard)))
        print(f"It's silent {took:.1f} s after somebody begins to say “ruko”, and the call hears {quiet:.0f} dB then.")
        print(f"It said {len(answer.said)} of {len(long)} letters.")
        assert answer.voice == "cut_off"
        assert 0 < len(answer.said) < len(long)
        assert long.startswith(answer.said)
        assert quiet < HEARD
        assert hearing.heard == 3
        assert len(claude.asked) == 2
        await program.ask("end_meeting")


@pytest.mark.skipif("BUILDBERRY_CALL_MINUTES" not in os.environ, reason="BUILDBERRY_CALL_MINUTES isn't set")
async def test_a_long_call_stays_inside_its_limits(start_program: StartProgram, data: Path) -> None:
    """The dialogue again and again, and every two minutes the agent speaks for ten seconds."""
    length = int(float(os.environ["BUILDBERRY_CALL_MINUTES"]) * 60_000)
    voice = soxr.resample(DIALOGUE[60_000 * MS : 70_000 * MS], MICROPHONE_RATE, VOICE_RATE).astype(np.int16).tobytes()

    async def used(room: MeetingRoom) -> dict[str, float]:
        """Memory in GB, and how many seconds of one processor thread so far."""
        files = {"memory.current": "memory", "memory.peak": "peak", "cpu.stat": "seconds", "memory.events": "killed"}
        said = {name: await room.inside("cat", f"/sys/fs/cgroup/{file}") for file, name in files.items()}
        return {
            "memory": int(said["memory"]) / 1e9,
            "peak": int(said["peak"]) / 1e9,
            "seconds": int(said["seconds"].split()[1]) / 1e6,
            "killed": int(said["killed"].split("oom_kill ")[1].split()[0]),
        }

    async with in_a_call(start_program, lambda _: ScriptedHearing(()), data) as (program, room, call):
        meeting = await program.start_meeting("meet")
        await reach(program, 1000)
        began, clock = reached(program), asyncio.get_running_loop().time()
        await call.say(loop=True)
        first = await used(room)
        lost: list[SoundLost] = []
        next_play = began + 60_000
        last = first
        print("\nminute  memory, GB  threads")
        async with asyncio.timeout(length / 1000 + 120):
            async for message in program.said:
                if isinstance(message, SoundLost):
                    lost.append(message)
                if not isinstance(message, SoundReached):
                    continue
                if message.at >= next_play:
                    next_play += 120_000
                    play = program.sound.play()
                    play.send(voice)
                    play.finish()
                    if (next_play // 60_000) % 10 == 1:
                        now = await used(room)
                        threads = (now["seconds"] - last["seconds"]) / 600
                        print(f"{message.at // 60_000:>6}  {now['memory']:>10.2f}  {threads:>7.2f}")
                        last = now
                if message.at >= began + length:
                    break
        took = asyncio.get_running_loop().time() - clock
        end = await used(room)
        threads = (end["seconds"] - first["seconds"]) / took
        print(f"{length / 60_000:.0f} minutes: at most {end['peak']:.2f} GB, {threads:.2f} threads on average.")
        print(f"{len(lost)} gaps. The sound took {took - length / 1000:+.2f} s longer than it's long.")
        assert end["killed"] == 0
        assert not lost
        assert abs(took - length / 1000) < 2
        # The last whole round of the dialogue is there too, at an even pace.
        round_length = len(DIALOGUE) // MS
        rounds = length // round_length - 1
        late = lateness(meeting, began + rounds * round_length, SPOKEN)
        print(f"In the last round, lines arrived {min(late):.0f} to {max(late):.0f} ms after they were said.")
        assert max(late) < MOST_LATE
        await program.ask("end_meeting")
