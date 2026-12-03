"""The sound of every meeting: live from the table or a Google Meet call, or from the recording it was started with.

A live meeting goes on until somebody ends it, whatever happens to its sound. A recorded one ends with its recording.
"""

import asyncio
import logging
import uuid
from collections.abc import Callable, Mapping
from functools import partial
from pathlib import Path

from ..bus import Bus
from ..contracts.events import EndMeeting, Feature, Meeting, StartMeeting
from ..contracts.inside import MeetingEnded, MeetingStarted
from ..hearing.base import Hearing
from ..hearing.choose import hearing_for
from ..hearing.dialogue import sound_of, version_of
from ..places import data_folder
from ..settings import SettingsError
from ..voice.own import WithoutOwnWords, own_words
from .call import caller_of
from .ready import tell_money, tell_room
from .recording import NotSound, Recording
from .saver import Saver
from .socket import LiveSound, line_of
from .source import listen

log = logging.getLogger(__name__)

FEATURES: tuple[Feature, ...] = ("table", "meet", "recordings")

TRY_AGAIN_SECONDS = 1.0
"""After something went wrong while listening. The sound waits for it."""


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


async def run(
    bus: Bus,
    find: Callable[[], Mapping[str, Path]] = recordings,
    speed: float = 1,
    hearing: Callable[[Meeting], Hearing] | None = None,
) -> None:
    """`hearing` is what turns a live meeting's sound into text, if it isn't what the settings say."""
    live_hearing = hearing or partial(hearing_for, tell=bus.publish)
    line, caller = line_of(bus), caller_of(bus)
    asked: StartMeeting | None = None
    listening: asyncio.Task[None] | None = None
    running = [asyncio.create_task(work) for work in (line.run(), caller.run(), tell_money(bus), tell_room(bus))]
    with bus.subscribe(StartMeeting, EndMeeting, MeetingStarted, MeetingEnded) as messages:
        try:
            async for message in messages:
                match message:
                    case MeetingStarted(meeting=meeting):
                        caller.meeting_started(meeting)
                    case MeetingEnded():
                        caller.meeting_ended()
                match message:
                    case StartMeeting():
                        asked = message
                    case MeetingStarted(meeting=meeting) if meeting.mode == "recording":
                        path = find().get(asked.recording or "") if asked else None
                        listening = asyncio.create_task(_play(bus, meeting, path, speed))
                        asked = None
                    case MeetingStarted(meeting=meeting) if meeting.mode != "recording":
                        saver = Saver(meeting.id)
                        live = line.begin(saver.reached)
                        listening = asyncio.create_task(_listen(bus, meeting, live, saver, live_hearing))
                    case EndMeeting():
                        line.finish()
                    case MeetingEnded():
                        line.meeting_ended()
                        if listening:
                            listening.cancel()
        finally:
            for task in (*running, *([listening] if listening else [])):
                task.cancel()


async def _listen(
    bus: Bus, meeting: Meeting, live: LiveSound, saver: Saver, hearing: Callable[[Meeting], Hearing]
) -> None:
    """Take in the live sound until the meeting is over. A mistake on the way doesn't end it."""
    with saver:
        while True:
            try:
                await listen(live, WithoutOwnWords(hearing(meeting), own_words(bus)), saver, bus)
                return
            except Exception:
                log.exception("listening to %s went wrong, so it starts again", meeting.id)
                await asyncio.sleep(TRY_AGAIN_SECONDS)


async def _play(bus: Bus, meeting: Meeting, path: Path | None, speed: float) -> None:
    try:
        if path is None:  # also when the program was stopped in the middle of it: the rest isn't played
            log.warning("there's no recording to play for %s, so it ends", meeting.id)
        else:
            hearing = hearing_for(meeting, bus.publish, version_of(path))
            recording = Recording(path, min(speed, hearing.fastest))
            with Saver(meeting.id) as saver:
                await listen(recording, hearing, saver, bus)
    except (NotSound, SettingsError) as problem:
        log.warning("%s", problem)
    except Exception:
        log.exception("playing the recording for %s went wrong", meeting.id)
    bus.publish(EndMeeting(request=uuid.uuid4().hex))
