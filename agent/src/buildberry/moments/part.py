"""Cuts a clip for every new record, and looks for what's too old when the program starts and once a day."""

import asyncio
import logging
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime

from ..bus import Bus
from ..contracts.events import Feature
from ..contracts.inside import MeetingEnded, RecordSaved, SoundReached
from ..hub.store import Store
from ..settings import load
from .clips import Clips, MomentsSettings
from .forget import forget_old

log = logging.getLogger(__name__)

FEATURES: tuple[Feature, ...] = ("clips",)

DAY = 24 * 60 * 60.0


async def run(bus: Bus, clock: Callable[[], datetime] = lambda: datetime.now(UTC), day: float = DAY) -> None:
    settings = load("moments", MomentsSettings)
    with bus.subscribe(RecordSaved, SoundReached, MeetingEnded) as messages, closing(Store()) as store:
        clips = Clips(bus, store, settings)
        clips.start()
        forgetting = asyncio.create_task(_forget_again_and_again(bus, store, settings, clock, day))
        try:
            async for message in messages:
                try:
                    clips.take(message)
                except Exception:
                    log.exception("%s went wrong", type(message).__name__)
        finally:
            forgetting.cancel()


async def _forget_again_and_again(
    bus: Bus, store: Store, settings: MomentsSettings, clock: Callable[[], datetime], day: float
) -> None:
    while True:
        try:
            forget_old(bus, store, settings, clock())
        except Exception:
            log.exception("what's too old couldn't be deleted")
        await asyncio.sleep(day)
