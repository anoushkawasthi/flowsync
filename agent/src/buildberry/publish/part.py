"""Saves decisions in the project's repo while the program runs, if the settings name one."""

import asyncio
import logging
from contextlib import closing

from ..bus import Bus
from ..contracts.inside import RecordSaved
from ..hub.store import Store
from ..settings import SettingsError, load
from .publisher import Publisher, before_start
from .repo import ProjectSettings

log = logging.getLogger(__name__)


async def run(bus: Bus) -> None:
    with bus.subscribe(RecordSaved) as messages, closing(Store()) as store:
        try:
            settings = load("project", ProjectSettings)
        except SettingsError as problem:
            log.warning("decisions aren't saved in a repo: %s", problem)
            settings = None
        if settings is None or not settings.repo:
            bus.publish(before_start())
            return
        publisher = Publisher(bus, store, settings)
        async with asyncio.TaskGroup() as group:
            saving = group.create_task(publisher.run())
            async for message in messages:
                publisher.take(message.record)
            saving.cancel()
