"""Finds the moment in the talk, and cuts its clip out of the saved sound."""

import logging
import wave
from collections.abc import Iterable
from datetime import timedelta
from itertools import pairwise
from pathlib import Path

from pydantic import Field

from ..bus import Bus
from ..contracts.base import Pattern
from ..contracts.decision import DecisionMoment, DecisionRecord
from ..contracts.events import Line
from ..contracts.inside import ClipCut, MeetingEnded, RecordSaved, SoundReached
from ..contracts.sound import MICROPHONE_RATE
from ..contracts.steps import ChangeCard
from ..hub.engine import NoClip
from ..hub.state import State
from ..hub.store import Store
from ..places import data_folder
from ..settings import Settings
from ..sound.saver import SAMPLE, SAMPLES_IN_MS, cut

log = logging.getLogger(__name__)

LONG_SILENCE = 8000
"""Milliseconds. The talk before a silence as long as this doesn't lead to the words after it."""


class MomentsSettings(Settings):
    shortest_seconds: float = Field(gt=0)
    longest_seconds: float = Field(gt=0)
    lines_before: int = Field(ge=0)
    around_seconds: float = Field(ge=0)
    keep_sound_days: float = 0
    keep_text_days: float = 0


def clip_of(decision: str) -> str:
    """The name of a decision's clip."""
    return "clip-" + decision.removeprefix("decision-")


def clip_file(clip: str) -> Path:
    """Where a clip is, if it's there."""
    return data_folder("clips") / f"{clip}.wav"


def span(record: DecisionRecord, moment: DecisionMoment, state: State, settings: MomentsSettings) -> tuple[int, int]:
    """Where the clip starts and ends in the meeting.

    It has the deciding words, the line that settled them and the lines before, as far as they fit. The deciding words
    always fit.
    """
    shortest, longest = int(settings.shortest_seconds * 1000), int(settings.longest_seconds * 1000)
    around = int(settings.around_seconds * 1000)
    start, end = max(moment.start - around, 0), moment.end + around
    if end - start > longest:
        start = min(max(_middle(moment, state) - longest // 2, start), end - longest)
        return start, start + longest

    lines = sorted((line for line in state.lines.values() if line.settled), key=lambda line: line.start)
    for line in _settled_by(record, state):
        first, last = min(start, max(line.start - around, 0)), max(end, line.end + around)
        if last - first <= longest:
            start, end = first, last
    until = [line for line in lines if line.start <= moment.start]
    for before, after in list(pairwise(until))[::-1][: settings.lines_before]:
        first = min(start, max(before.start - around, 0))
        if after.start - before.end >= LONG_SILENCE or end - first > longest:
            break
        start = first
    start = max(min(start, end - shortest), 0)
    return start, max(end, start + shortest)


def _settled_by(record: DecisionRecord, state: State) -> Iterable[Line]:
    """The lines on the step that made it final. The record was decided when that step was made."""
    assert state.meeting is not None
    for step in state.steps:
        action = step.action
        if (
            isinstance(action, ChangeCard)
            and action.changes.kind == "decision"
            and state.meeting.began_at + timedelta(milliseconds=step.at) == record.shared.decided_at
        ):
            yield from (state.lines[line] for line in step.lines if line in state.lines)


def _middle(moment: DecisionMoment, state: State) -> int:
    """About where the words are in a very long line."""
    for line in state.lines.values():
        if (line.start, line.end) == (moment.start, moment.end) and (place := line.text.find(moment.words)) >= 0:
            share = (place + len(moment.words) / 2) / len(line.text)
            return int(moment.start + share * (moment.end - moment.start))
    return moment.end


class Clips:
    """Cuts the clip of each decision as soon as the sound is there."""

    def __init__(self, bus: Bus, store: Store, settings: MomentsSettings) -> None:
        self._bus = bus
        self._store = store
        self._settings = settings
        self._waiting: dict[str, tuple[DecisionRecord, int, int]] = {}
        """Decisions whose clip would end after the sound that has arrived, and where it starts and ends."""

    def start(self) -> None:
        """Cut what the program was stopped before, and try again what failed."""
        for record in self._store.records().values():
            if record.private.moment and record.private.moment.no_clip in ("being_cut", "failed"):
                self._plan(record, record.private.moment)

    def take(self, message: Pattern) -> None:
        match message:
            case RecordSaved(record=record):
                if record.private.moment and record.private.moment.no_clip == "being_cut":
                    self._plan(record, record.private.moment)
            case SoundReached(at=at):
                for name, (record, start, end) in list(self._waiting.items()):
                    if end <= at:
                        del self._waiting[name]
                        self._cut(record, start, end, over=False)
            case MeetingEnded():
                for record, start, end in self._waiting.values():
                    self._cut(record, start, end, over=True)
                self._waiting.clear()

    def _plan(self, record: DecisionRecord, moment: DecisionMoment) -> None:
        state = self._store.load(record.shared.meeting_id or "")
        if state is None:
            self._tell(record, None, "no_sound")
            return
        start, end = span(record, moment, state, self._settings)
        if state.on and state.clock < end:
            self._waiting[record.shared.id] = record, start, end
        else:
            self._cut(record, start, end, over=not state.on)

    def _cut(self, record: DecisionRecord, start: int, end: int, *, over: bool) -> None:
        """It's done in one go, so a meeting's voices can't be deleted in the middle of it."""
        moment, meeting = record.private.moment, record.shared.meeting_id
        assert moment is not None and meeting is not None
        try:
            samples = cut(meeting, start, end)
            said = samples[_bytes(moment.start - start) : _bytes(moment.end - start)]
            if not any(said):  # it was lost on the way, or listening was paused
                self._tell(record, None, "no_sound")
                return
            clip = clip_of(record.shared.id)
            _write(clip_file(clip), samples)
        except FileNotFoundError:  # the sound of a meeting that's on is never deleted
            self._tell(record, None, "deleted" if over else "no_sound")
        except OSError:
            log.exception("the clip of %s can't be cut", record.shared.id)
            self._tell(record, None, "failed")
        else:
            self._tell(record, clip, None, start)

    def _tell(
        self, record: DecisionRecord, clip: str | None, no_clip: NoClip | None, clip_start: int | None = None
    ) -> None:
        self._bus.publish(ClipCut(decision=record.shared.id, clip=clip, clip_start=clip_start, no_clip=no_clip))


def _bytes(ms: int) -> int:
    return max(ms, 0) * SAMPLES_IN_MS * SAMPLE


def _write(path: Path, samples: bytes) -> None:
    """Nobody ever finds half a clip there."""
    unfinished = path.with_suffix(".part")
    with unfinished.open("wb") as bare, wave.open(bare) as file:
        file.setnchannels(1)
        file.setsampwidth(SAMPLE)
        file.setframerate(MICROPHONE_RATE)
        file.writeframes(samples)
    unfinished.replace(path)
