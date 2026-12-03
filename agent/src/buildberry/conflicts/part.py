"""The question about a new decision that goes against an older one, as a part of the running program."""

from collections.abc import Callable
from contextlib import closing

from ..bus import Bus
from ..claude import Claude
from ..contracts.events import Feature
from ..hub.store import Store
from .follow import TAKEN, Conflicts

FEATURES: tuple[Feature, ...] = ("conflict_question",)


async def run(bus: Bus, make_claude: Callable[[], Claude] = Claude) -> None:
    with bus.subscribe(*TAKEN) as messages, closing(Store()) as store:
        async with make_claude() as claude:
            conflicts = Conflicts(bus, claude, store)
            try:
                async for message in messages:
                    conflicts.take(message)
            finally:
                conflicts.close()
