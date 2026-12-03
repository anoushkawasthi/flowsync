"""Keeps the last few minutes of the shared screen in memory, and saves a picture when a card needs it.

Each picture is on the screen from its time until the next picture, until the sharing ended, or until the add-on has
said nothing for `quiet_seconds`. A card needs the picture that was on the screen when its words were said, which is
when its last line started. A card comes a few seconds after the words, so the screen may have changed by then.
"""

import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from ..bus import Bus
from ..contracts.base import Pattern
from ..contracts.events import Heard, Screen, ScreenShown, StepMade
from ..contracts.inside import MeetingEnded, MeetingStarted, SoundReached
from .messages import ScreenArrived, SharingEnded, SharingGoesOn
from .pictures import Kind
from .saved import ScreensSettings, save_list, save_picture, screens_of

log = logging.getLogger(__name__)

WANTED = frozenset({"job", "idea", "decision"})
"""The kinds of card that get a picture."""

MOST_AHEAD = 2000
"""Milliseconds. The meeting's clock is only told once a second, so it's guessed in between, but never further."""


@dataclass
class Shot:
    """One picture in memory."""

    id: str
    at: int
    kind: Kind
    picture: bytes
    width: int
    height: int
    until: int | None = None
    """When it was no longer on the screen, or None while it is."""
    heard_of: int = 0
    """When the add-on last said it's still there."""


class Screens:
    """The pictures of the meeting that's on. It's told everything the part hears, in order."""

    def __init__(self, bus: Bus, settings: ScreensSettings, clock: Callable[[], float] = time.monotonic) -> None:
        self._bus = bus
        self._settings = settings
        self._clock = clock
        self._meeting: str | None = None
        self._reached = 0
        self._reached_when = 0.0
        self._shots: list[Shot] = []
        self._lines: dict[str, int] = {}
        """When each line started."""
        self._saved: dict[str, Screen] = {}
        self._carded: set[str] = set()
        """The cards that have their picture, or never get one."""

    @property
    def in_memory(self) -> int:
        return len(self._shots)

    def take(self, message: Pattern) -> None:
        match message:
            case MeetingStarted(meeting=meeting):
                self._begin(meeting.id if meeting.mode == "meet" else None)
            case MeetingEnded():
                self._begin(None)
            case SoundReached(at=at):
                self._reached, self._reached_when = max(self._reached, at), self._clock()
                self._forget_old()
            case Heard(line=line):
                self._lines[line.id] = line.start
            case ScreenArrived() if message.meeting == self._meeting:
                self._arrived(message)
            case SharingGoesOn() if message.meeting == self._meeting:
                if self._shots and self._shots[-1].until is None:
                    self._shots[-1].heard_of = self._now()
            case SharingEnded() if message.meeting == self._meeting:
                self._end_sharing(self._now())
            case StepMade():
                self._cards(message)

    def _begin(self, meeting: str | None) -> None:
        """Start over, for a Google Meet meeting or for none. Nothing stays in memory."""
        self._meeting = meeting
        self._reached, self._reached_when = 0, self._clock()
        self._shots, self._lines, self._carded = [], {}, set()
        self._saved = {} if meeting is None else {one.id: one for one in screens_of(meeting)}
        for screen in self._saved.values():
            self._carded.update(screen.cards)

    def _now(self) -> int:
        """The meeting's time now, as near as it can be told."""
        ahead = (self._clock() - self._reached_when) * 1000
        return self._reached + int(min(max(ahead, 0), MOST_AHEAD))

    def _arrived(self, message: ScreenArrived) -> None:
        now = self._now()
        self._end_sharing(now)
        name = f"screen-{uuid.uuid4().hex[:16]}"
        self._shots.append(Shot(name, now, message.kind, message.picture, message.width, message.height, heard_of=now))
        self._forget_old()

    def _end_sharing(self, now: int) -> None:
        if self._shots and self._shots[-1].until is None:
            last = self._shots[-1]
            last.until = max(min(now, self._quiet_after(last)), last.at)

    def _quiet_after(self, shot: Shot) -> int:
        return shot.heard_of + int(self._settings.quiet_seconds * 1000)

    def _until(self, shot: Shot) -> int:
        """Until when it was on the screen, as far as is known now."""
        return shot.until if shot.until is not None else self._quiet_after(shot)

    def _forget_old(self) -> None:
        before = self._now() - int(self._settings.keep_seconds * 1000)
        self._shots = [shot for shot in self._shots if self._until(shot) >= before]

    def shown_at(self, at: int) -> Shot | None:
        """The picture that was on the screen then, if any."""
        for shot in reversed(self._shots):
            if shot.at <= at < self._until(shot):
                return shot
        return None

    def _cards(self, message: StepMade) -> None:
        if self._meeting is None:
            return
        for card in message.cards:
            if card.id in self._carded or card.kind not in WANTED or card.withdrawn is not None:
                continue
            self._carded.add(card.id)  # it never gets another, even if this one can't be saved
            starts = [self._lines[line] for line in message.step.lines or card.lines if line in self._lines]
            said = starts[-1] if starts else message.step.at
            shot = self.shown_at(said)
            if shot is not None:
                self._give(shot, card.id)

    def _give(self, shot: Shot, card: str) -> None:
        assert self._meeting is not None
        before = self._saved.get(shot.id)
        try:
            if before is None:
                save_picture(shot.id, shot.kind, shot.picture)
            screen = Screen(
                id=shot.id,
                at=shot.at,
                width=shot.width,
                height=shot.height,
                cards=(*before.cards, card) if before else (card,),
            )
            saved = {**self._saved, shot.id: screen}
            save_list(self._meeting, list(saved.values()))
        except OSError as error:
            log.warning("the picture of the screen for %s couldn't be saved: %s", card, error)
            return
        self._saved = saved
        self._bus.publish(ScreenShown(at=self._now(), screen=screen))
