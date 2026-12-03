"""Play a recorded meeting into the program, as if it were live.

It runs the whole program at its usual address and starts a meeting with the recording: any common sound file, or a
video's sound. The live text is also printed here. The meeting and its sound are kept in the data folder like any other.

The test dialogue's text is known beforehand, so it needs no speech service. Its sound is in
`contracts/samples/dialogue/`. Other recordings are sent to the speech service that `agent/settings/hearing.toml` names,
and so is the dialogue with `BUILDBERRY_HEARING_HEAR_THE_DIALOGUE=true`.
"""

import uuid
from functools import partial
from pathlib import Path
from typing import Annotated

import typer

from buildberry import discover
from buildberry.bus import Bus
from buildberry.contracts.events import Heard, SoundLost, StartMeeting
from buildberry.contracts.inside import MeetingEnded
from buildberry.discover import Part
from buildberry.hearing.dialogue import dialogue, version_of
from buildberry.hub.engine import HubSettings
from buildberry.hub.server import serve
from buildberry.hub.store import Store, StoreInUse
from buildberry.settings import SettingsError, load
from buildberry.sound import part as sound
from buildberry.sound.recording import NotSound, Recording


def run(
    recording: Annotated[Path, typer.Option(help="The sound file to play.")],
    speed: Annotated[
        float, typer.Option(min=0.1, help="How many times faster, as far as the hearing allows. `inf`: no waiting.")
    ] = 1,
) -> None:
    try:
        Recording(recording)  # says what's wrong with the file before anything starts
        unfinished = _unfinished()
        parts = [found for found in discover.parts() if found.name != "sound"]
        play = partial(sound.run, find=lambda: {recording.name: recording}, speed=speed)
        parts += [Part("sound", play, sound.FEATURES), Part("listen", partial(_start, recording, unfinished), ())]
        serve(load("hub", HubSettings), parts)
    except (NotSound, SettingsError, StoreInUse) as problem:
        raise SystemExit(str(problem)) from None


def _unfinished() -> bool:
    """Whether an earlier recording was stopped in the middle. The program then ends that meeting first."""
    store = Store()
    latest = store.meetings()[:1]
    store.close()
    if not latest or latest[0].length is not None:
        return False
    if latest[0].mode != "recording":
        raise SystemExit(f"The meeting `{latest[0].title}` is still on. Run `buildberry start` and end it first.")
    return True


async def _start(recording: Path, unfinished: bool, bus: Bus) -> None:
    with bus.subscribe(Heard, SoundLost, MeetingEnded) as messages:
        while unfinished:
            unfinished = not isinstance(await anext(messages), MeetingEnded)
        version = version_of(recording)
        known = dialogue(version) if version else None
        bus.publish(
            StartMeeting(
                request=uuid.uuid4().hex,
                mode="recording",
                title=known.title if known else recording.stem,
                people=known.people if known else (),
                words=known.words if known else (),
                recording=recording.name,
            )
        )
        async for message in messages:
            match message:
                case Heard(line=line) if line.settled:
                    print(f"{_time(line.start)}  {line.speaker or 'somebody'}: {line.text}", flush=True)
                case SoundLost(gap=gap):
                    print(f"{_time(gap.start)}  (sound lost until {_time(gap.end)})", flush=True)
                case MeetingEnded(meeting=meeting):
                    print(f"{_time(meeting.length or 0)}  The meeting is over. Ctrl+C stops the program.", flush=True)


def _time(at: int) -> str:
    return f"{at // 60_000:02}:{at // 1000 % 60:02}.{at // 100 % 10}"
