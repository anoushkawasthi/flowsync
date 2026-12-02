"""The notes, as a part of the running program."""

from collections.abc import Callable
from contextlib import closing

from ..bus import Bus
from ..claude import Claude
from ..contracts.events import Feature
from ..hub.store import Store
from ..settings import load
from .follow import TAKEN, Notes, NotesSettings

FEATURES: tuple[Feature, ...] = ("final_question",)


async def run(bus: Bus, make_claude: Callable[[], Claude] = Claude) -> None:
    with bus.subscribe(*TAKEN) as messages, closing(Store()) as store:
        async with make_claude() as claude:
            notes = Notes(bus, claude, store, load("notes", NotesSettings))
            notes.look_at_board()  # somebody may have settled something just before the program was stopped
            try:
                async for message in messages:
                    notes.take(message)
            finally:
                notes.close()
