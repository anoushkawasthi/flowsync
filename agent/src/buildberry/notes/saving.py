"""Saves a decision that wasn't made in a meeting, such as one from Slack or from the team's sheet.

The record goes to the hub, which saves it like one from a meeting. Whoever wrote it waits until it has.
"""

import asyncio
from collections.abc import Iterable, Mapping

from ..bus import Bus
from ..contracts.decision import DecisionRecord
from ..contracts.inside import RecordSaved, RecordWritten
from .names import People, tidy


class SaveFailed(Exception):
    """The hub didn't save a record in time, or refused it."""


class Saver:
    def __init__(self, bus: Bus, seconds: float, records: Mapping[str, DecisionRecord]) -> None:
        self._bus = bus
        self._seconds = seconds
        self.records = dict(records)
        self._waiting: dict[str, list[asyncio.Future[None]]] = {}

    def take(self, message: RecordSaved) -> None:
        record = message.record
        self.records[record.shared.id] = record
        for waiting in self._waiting.pop(record.shared.id, []):
            if not waiting.done():
                waiting.set_result(None)

    async def write(self, record: DecisionRecord) -> None:
        """Hand the record to the hub, and wait until it has saved it."""
        saved = asyncio.get_running_loop().create_future()
        self._waiting.setdefault(record.shared.id, []).append(saved)
        self._bus.publish(RecordWritten(record=record))
        try:
            await asyncio.wait_for(saved, self._seconds)
        except TimeoutError:
            raise SaveFailed(f"{record.shared.id} wasn't saved in {self._seconds:.0f} seconds") from None

    async def goes_against(self, name: str, others: Iterable[str]) -> None:
        """Note in this record that it goes against the others, which still count too."""
        record = self.records[name]
        links = tuple(dict.fromkeys((*record.shared.conflicts_with, *others)))
        if links != record.shared.conflicts_with:
            shared = record.shared.model_copy(update={"conflicts_with": links})
            await self.write(record.model_copy(update={"shared": shared}))


def clean(text: str, people: People, *, in_doubt: bool = False) -> str:
    """A text for the shared half: one line, without anybody's name."""
    text = people.out_of(tidy(text), in_doubt=in_doubt)
    return text[:1].upper() + text[1:]
