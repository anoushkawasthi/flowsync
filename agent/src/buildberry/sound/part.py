"""Plays the recording a meeting was started with, and ends the meeting when the recording does."""

import asyncio
import logging
import uuid
from collections.abc import Callable, Mapping
from pathlib import Path

from ..bus import Bus
from ..contracts.events import EndMeeting, Feature, Meeting, StartMeeting
from ..contracts.inside import MeetingEnded, MeetingStarted
from ..hearing.dialogue import lines_of, sound_of, version_of
from ..hearing.script import ScriptedHearing
from ..places import data_folder
from .recording import NotSound, Recording
from .saver import Saver
from .source import listen

log = logging.getLogger(__name__)

FEATURES: tuple[Feature, ...] = ("recordings",)


def recordings() -> dict[str, Path]:
    """What can be played, by the name that `start_meeting` takes: the test dialogue, then the private recordings.

    Those are the files in the folder `recordings` of the data folder.
    """
    found = {
        "Test dialogue, the team corrects itself": sound_of("corrected"),
        "Test dialogue, nobody notices": sound_of("not_corrected"),
    }
    private = sorted(data_folder("recordings").iterdir())
    return found | {path.name: path for path in private if path.is_file() and not path.name.startswith(".")}


async def run(bus: Bus, find: Callable[[], Mapping[str, Path]] = recordings, speed: float = 1) -> None:
    asked: StartMeeting | None = None
    playing: asyncio.Task[None] | None = None
    with bus.subscribe(StartMeeting, MeetingStarted, MeetingEnded) as messages:
        try:
            async for message in messages:
                match message:
                    case StartMeeting():
                        asked = message
                    case MeetingStarted(meeting=meeting) if meeting.mode == "recording":
                        path = find().get(asked.recording or "") if asked else None
                        playing = asyncio.create_task(_play(bus, meeting, path, speed))
                        asked = None
                    case MeetingEnded() if playing:
                        playing.cancel()
        finally:
            if playing:
                playing.cancel()


async def _play(bus: Bus, meeting: Meeting, path: Path | None, speed: float) -> None:
    try:
        if path is None:  # also when the program was stopped in the middle of it: the rest isn't played
            log.warning("there's no recording to play for %s, so it ends", meeting.id)
        else:
            version = version_of(path)
            hearing = ScriptedHearing(lines_of(version) if version else ())
            recording = Recording(path, min(speed, hearing.fastest))
            with Saver(meeting.id) as saver:
                await listen(recording, hearing, saver, bus)
    except NotSound as problem:
        log.warning("%s", problem)
    except Exception:
        log.exception("playing the recording for %s went wrong", meeting.id)
    bus.publish(EndMeeting(request=uuid.uuid4().hex))
