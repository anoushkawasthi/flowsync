"""Follows the meeting, the talk and the board, and takes the pictures that `hub/routes/screens.py` hands on."""

import logging

from ..bus import Bus
from ..contracts.events import Feature, Heard, StepMade
from ..contracts.inside import MeetingEnded, MeetingStarted, SoundReached
from ..settings import load
from .keep import Screens
from .messages import ScreenArrived, SharingEnded, SharingGoesOn
from .saved import ScreensSettings

log = logging.getLogger(__name__)

FEATURES: tuple[Feature, ...] = ("screens",)

TAKEN = (MeetingStarted, MeetingEnded, SoundReached, Heard, StepMade, ScreenArrived, SharingGoesOn, SharingEnded)


async def run(bus: Bus) -> None:
    await follow(bus, Screens(bus, load("screens", ScreensSettings)))


async def follow(bus: Bus, screens: Screens) -> None:
    with bus.subscribe(*TAKEN) as messages:
        async for message in messages:
            try:
                screens.take(message)
            except Exception as error:  # a picture never disturbs the meeting
                log.warning("%s went wrong for the shared screen: %r", type(message).__name__, error)
