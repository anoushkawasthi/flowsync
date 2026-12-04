"""Makes decisions out of rows that people type into the sheet, each exactly once.

    read → kept in the notes with its record → its row gets the ID → saved → compared with the older decisions

A row has its ID before anything is saved. So a row that's changed or gone by then is simply read again, and after a
restart the notes say where to go on.
"""

import logging
import re
from collections.abc import Container, Iterable
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from ..claude import Claude, ClaudeError
from ..conflicts.compare import compare
from ..contracts.decision import DecisionRecord, PrivateDecision, SharedDecision
from ..notes.names import People, tidy
from ..notes.saving import Saver, clean
from ..notes.words import name_for
from ..settings import SettingsError
from .sheet import TypedRow

log = logging.getLogger(__name__)

PREFIX = "decision-sheet"
"""No other part gives such an ID, so none can be taken while a row waits for its own."""

LONGEST_TITLE, LONGEST_TEXT, LONGEST_NAME = 60, 600, 80

_SENTENCE = re.compile(r"(?<=[.!?;])\s")


class Typed(BaseModel):
    """A typed decision on its way to the hub."""

    row: TypedRow
    record: DecisionRecord
    has_row: bool = False
    """Whether its row has the ID."""


def make_record(
    row: TypedRow, sheet: str, people: Iterable[str], taken: Container[str], zone: ZoneInfo
) -> DecisionRecord:
    who = _cut(tidy(row.who), LONGEST_NAME)
    names = People({*people, who} - {""})
    decision = tidy(row.decision)
    title = clean(_cut(_SENTENCE.split(decision)[0].rstrip(".;"), LONGEST_TITLE), names, in_doubt=True)
    shared = SharedDecision(
        id=name_for(PREFIX, names.out_of_id(title), taken),
        title=title,
        choice=clean(_cut(decision, LONGEST_TEXT), names),
        why=clean(_cut(tidy(row.why), LONGEST_TEXT), names),
        status="final",
        decided_at=_decided_at(row.when, zone),
        meeting_id=None,
    )
    return DecisionRecord(shared=shared, private=PrivateDecision(confirmed_by=who or None, sheet=sheet))


async def save(typed: Typed, saver: Saver, claude: Claude) -> None:
    """Save it if it isn't yet, and link it with the decisions it goes against. All of them still count."""
    name = typed.record.shared.id
    if name not in saver.records:
        await saver.write(typed.record)
    new = saver.records[name].shared
    older = [one.shared for one in saver.records.values() if one.shared.status == "final" and one.shared.id != name]
    if new.status != "final" or not older:
        return
    try:
        found = await compare(claude, f"{new.title}: {new.choice}", None, older)
    except (ClaudeError, SettingsError) as problem:
        log.warning("%s from the sheet couldn't be compared: %s", name, problem)
        return
    against = [one.record for one in found]
    await saver.goes_against(name, against)
    for other in against:
        await saver.goes_against(other, [name])


def _decided_at(when: str, zone: ZoneInfo) -> datetime:
    """The day in the cell, if it's a real one that has come. Otherwise now."""
    now = datetime.now(UTC)
    try:
        day = date.fromisoformat(when.strip())
    except ValueError:
        return now
    if day.year < 2000 or day >= now.astimezone(zone).date():  # Sheets keeps a time without a day as one in 1899
        return now
    return datetime.combine(day, time(12), zone).astimezone(UTC)


def _cut(text: str, most: int) -> str:
    if len(text) <= most:
        return text
    return (text[:most].rpartition(" ")[0] or text[:most]).rstrip(" ,;:") + "…"
