"""Keeps the team's Google Sheet up to date while the program runs, if one has been set up."""

import asyncio
import logging
from collections.abc import Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..bus import Bus
from ..claude import Claude
from ..hub.engine import HubSettings
from ..hub.server import ADDRESS
from ..settings import SettingsError, load
from .keeper import TAKEN, Keeper, TrackerSettings, health
from .rows import Writer
from .sheet import find_place

log = logging.getLogger(__name__)

NOT_SET_UP = "The team's jobs aren't kept in a Google Sheet. To set one up, run `buildberry tracker`."


async def run(bus: Bus, make_claude: Callable[[], Claude] = Claude) -> None:
    with bus.subscribe(*TAKEN) as messages:
        place = find_place()
        if place is None:
            log.info(NOT_SET_UP)
            bus.publish(health("off", NOT_SET_UP))
            return
        try:
            settings = load("tracker", TrackerSettings)
            writer = make_writer(settings, load("hub", HubSettings))
        except SettingsError as problem:
            bus.publish(health("down", str(problem)))
            return
        async with make_claude() as claude, asyncio.TaskGroup() as group:
            keeper = Keeper(bus, claude, place, settings, writer)
            keeping = group.create_task(keeper.run())
            async for message in messages:
                keeper.take(message)
            keeping.cancel()


def make_writer(settings: TrackerSettings, hub: HubSettings) -> Writer:
    try:
        zone = ZoneInfo(settings.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise SettingsError(
            f"`timezone` in tracker.toml takes a name such as Asia/Kolkata, not {settings.timezone}."
        ) from None
    address = settings.address or next(iter(hub.pages.split()), f"http://{ADDRESS}:{hub.port}")
    return Writer(zone, address.rstrip("/"))
