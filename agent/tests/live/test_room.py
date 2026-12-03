"""The pretend room: the agent speaks from the laptop's speaker, and the laptop's microphone hears that with a delay.

It needs a container image with PipeWire and Chrome, named by `BUILDBERRY_ROOM_IMAGE`. `pytest -s` prints the numbers.
"""

import os
import wave
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import numpy.typing as npt
import pytest
import soxr

from buildberry.contracts.events import Meeting
from buildberry.contracts.inside import SoundReached
from buildberry.contracts.sound import MICROPHONE_RATE, VOICE_RATE
from buildberry.hearing.base import Hearing
from buildberry.hearing.dialogue import lines_of, sound_of
from buildberry.hearing.script import ScriptedHearing
from buildberry.sound.recording import _pieces_of
from buildberry.sound.saver import cut

if TYPE_CHECKING:
    from .conftest import Program, StartRoom

type Samples = npt.NDArray[np.float64]

MS = MICROPHONE_RATE // 1000
BEGINS = 3000
SPEAKS = 24_000
HEARD = -45
"""In decibels. The people in the dialogue speak at about -20."""
PERSON = (12_000, 18_000)
"""While a person speaks over the agent, counted from when the agent begins."""


def dialogue(start: int, length: int) -> Samples:
    whole = np.frombuffer(b"".join(_pieces_of(sound_of("corrected"))), np.int16).astype(float)
    return whole[start * MS : (start + length) * MS]


def level(sound: Samples) -> float:
    """In decibels, where 0 is as loud as it gets."""
    return 20 * np.log10(np.sqrt(np.mean(sound**2)) / 32768 + 1e-6)


async def reach(program: "Program", at: int) -> None:
    await program.until(SoundReached, lambda reached: reached.at >= at, seconds=60)


@pytest.mark.skipif("BUILDBERRY_ROOM_IMAGE" not in os.environ, reason="BUILDBERRY_ROOM_IMAGE names no image")
@pytest.mark.parametrize("echo", [100, 50])
async def test_the_agent_doesnt_hear_itself(
    echo: int,
    start_program: "Callable[[Callable[[Meeting], Hearing]], Program]",
    start_room: "StartRoom",
    tmp_path: Path,
) -> None:
    voice = soxr.resample(dialogue(60_000, SPEAKS), MICROPHONE_RATE, VOICE_RATE)
    person = dialogue(lines_of("corrected")[1].start, PERSON[1] - PERSON[0])
    said = tmp_path / "person.wav"
    with wave.open(str(said), "wb") as file:
        file.setparams((1, 2, MICROPHONE_RATE, 0, "NONE", ""))
        file.writeframes(person.astype(np.int16).tobytes())

    async def meeting(way: str, talks: bool) -> Samples:
        """What's saved of a meeting in which the agent speaks."""
        async with start_program(lambda _: ScriptedHearing(())) as program:
            page = await start_room(f"{program.address}/#{way}", echo)
            on = await program.start_meeting()
            assert await page.run("sound.open()") is True
            await reach(program, BEGINS)
            play = program.sound.play()
            play.send(voice.astype(np.int16).tobytes())
            play.finish()
            if talks:
                await reach(program, BEGINS + PERSON[0])
                page.say(said)
            await reach(program, BEGINS + SPEAKS + 1000)
            assert play.heard_ms > SPEAKS - 1000
            await program.ask("end_meeting")
            return np.frombuffer(cut(on.id, BEGINS, BEGINS + SPEAKS), np.int16).astype(float)

    raw = await meeting("as-it-is", False)
    cleaned = await meeting("cleaned", False)
    both = await meeting("cleaned", True)

    def seconds(sound: Samples) -> list[float]:
        return [level(part) for part in np.split(sound, SPEAKS // 1000)]

    def heard(sound: Samples) -> npt.NDArray[np.bool_]:
        return np.array([level(part) for part in np.split(sound, SPEAKS // 20)]) > HEARD

    gets_through = 100 * np.mean(heard(cleaned)[heard(raw)])
    removed = np.median(seconds(raw)) - np.median(seconds(cleaned))
    over = slice((PERSON[0] + 500) * MS, (PERSON[1] - 500) * MS)
    print(f"\nWith the echo at {echo} %, the agent's voice comes back at {level(raw):.0f} dB.")
    print(f"  Cleaned it's {removed:.0f} dB weaker, and {max(seconds(cleaned)):.0f} dB in its loudest second.")
    print(f"  {gets_through:.1f} % of its speech is still above {HEARD} dB.")
    print(f"  A person who speaks over it, at {level(person):.0f} dB, arrives at {level(both[over]):.0f} dB.")
    assert removed > 30
    assert abs(level(both[over]) - level(person)) < 10
