"""Being called, as a part of the running program."""

import asyncio
from collections.abc import Callable
from contextlib import closing

from ..answer import open_lookups
from ..bus import Bus
from ..claude import Claude
from ..contracts.events import Feature
from ..hub.store import Store
from .agent import TAKEN, Agent
from .calls import called_settings

FEATURES: tuple[Feature, ...] = ("ask",)


async def run(bus: Bus, make_claude: Callable[[], Claude] = Claude) -> None:
    with bus.subscribe(*TAKEN) as messages, closing(Store()) as store:
        async with make_claude() as claude, open_lookups() as lookups:
            agent = Agent(bus, claude, store, called_settings(), lookups)
            working = asyncio.create_task(agent.run())
            try:
                async for message in messages:
                    agent.take(message)
            finally:
                working.cancel()
                await asyncio.gather(working, return_exceptions=True)
