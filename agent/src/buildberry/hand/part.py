"""The raised hand, as a part of the running program."""

from collections.abc import Callable
from contextlib import closing

from ..bus import Bus
from ..claude import Claude
from ..contracts.events import Feature
from ..hub.store import Store
from ..places import data_folder
from ..settings import load
from .watch import TAKEN, HandSettings, Watch

FEATURES: tuple[Feature, ...] = ("hand",)


async def run(bus: Bus, make_claude: Callable[[], Claude] = Claude) -> None:
    with bus.subscribe(*TAKEN) as messages, closing(Store()) as store:
        async with make_claude() as claude:
            watch = Watch(bus, claude, store, load("hand", HandSettings), data_folder("hands"))
            try:
                async for message in messages:
                    watch.take(message)
            finally:
                watch.close()
