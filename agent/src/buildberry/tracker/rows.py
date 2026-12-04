"""What the sheet should say about each job and each decision, from what the hub has saved."""

from collections.abc import Container, Iterable, Mapping
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from ..contracts.decision import DecisionRecord, DecisionStatus
from ..contracts.events import Meeting
from ..contracts.steps import Card
from ..hub.state import State
from ..hub.store import Store
from ..notes.names import tidy
from ..notes.words import people_in, speaker_of
from .choose import Choice, Given
from .sheet import Link, Row

STATES: dict[DecisionStatus, str] = {
    "final": "Final",
    "replaced": "Replaced",
    "needs_another_look": "Needs another look",
    "idea": "Undone",
    "withdrawn": "Undone",
}
"""As the sheet says it. The script colours them by these words."""

COUNTS: Container[DecisionStatus] = ("final", "replaced", "needs_another_look")


@dataclass(frozen=True)
class Job:
    """A card that's a job, or was one when its row was made."""

    card: Card
    meeting: Meeting
    given: Given

    @property
    def id(self) -> str:
        """Its row's. A card's own ID is only good inside its meeting."""
        return f"{self.meeting.id}/{self.card.id}"

    @property
    def is_one(self) -> bool:
        return self.card.kind == "job"

    @property
    def done(self) -> bool:
        return self.is_one and self.card.status == "done"

    @property
    def withdrawn(self) -> bool:
        return self.card.withdrawn is not None or not self.is_one


@dataclass(frozen=True)
class Read:
    """What's in one meeting for the sheet."""

    meeting: Meeting
    jobs: tuple[Job, ...]
    cards: Mapping[str, str]
    """The card of each decision, by the record's ID."""
    people: tuple[str, ...]


@dataclass(frozen=True)
class Saved:
    """What's in the hub's store."""

    latest: str | None
    meetings: dict[str, Read]
    records: dict[str, DecisionRecord]
    people: frozenset[str] = frozenset()
    """Who was named at the start of any meeting."""


def read_saved(since: str | None, known: Mapping[str, Read], rows: Container[str], folder: Path | None = None) -> Saved:
    """Read the store, in a thread of its own. The meetings in `known` aren't read again.

    Jobs are wanted from the meeting `since` on, or of every meeting if it's None. Earlier meetings are only read for
    their decisions. `rows` are the jobs that may have a row.
    """
    with closing(Store(folder) if folder else Store()) as store:
        all_meetings = store.meetings()
        meetings = [meeting.id for meeting in all_meetings]
        records = store.records()
        with_jobs = set(meetings[: meetings.index(since) + 1] if since in meetings else meetings)
        named = {record.shared.meeting_id for record in records.values() if record.shared.meeting_id in meetings}
        read = dict(known)
        for name in (with_jobs | named) - known.keys():
            if state := store.load(name):
                read[name] = read_meeting(state, rows)
                if name not in with_jobs:
                    read[name] = replace(read[name], jobs=())
        people = frozenset(person for meeting in all_meetings for person in meeting.people)
        return Saved(latest=meetings[0] if meetings else None, meetings=read, records=records, people=people)


def read_meeting(state: State, rows: Container[str] = ()) -> Read:
    meeting = state.meeting
    assert meeting is not None
    jobs = (
        Job(card=card, meeting=meeting, given=_given(card, state))
        for card in state.replay.board.cards
        if card.kind == "job" or f"{meeting.id}/{card.id}" in rows
    )
    return Read(
        meeting=meeting,
        jobs=tuple(jobs),
        cards={card.record: card.id for card in state.replay.board.cards if card.record and card.withdrawn is None},
        people=tuple(sorted({name for person in people_in(state) if (name := tidy(person))})),
    )


def _given(card: Card, state: State) -> Given:
    lines = (state.lines[name] for name in card.lines if name in state.lines)
    return Given(tidy(card.text), tuple((speaker_of(line, state), line.text) for line in lines))


@dataclass(frozen=True)
class Writer:
    """Writes rows for one team: its time zone, and the address its pages are opened at."""

    zone: ZoneInfo
    address: str

    def today(self) -> date:
        return datetime.now(self.zone).date()

    def job(self, job: Job, choice: Choice, delivered: date | None, done: bool, heard: bool | None) -> Row:
        card = job.card
        cells: dict[str, str | Link] = {
            "Product": choice.product,
            "Team": choice.team,
            "Assigned to": tidy(card.owner or ""),
            "Priority": choice.priority,
            "Task": tidy(card.text),
            "Due date": _day(card.due),
            "Date delivered": _day(delivered),
            "Remarks": self._link(job.meeting, card.id, job.meeting.began_at + timedelta(milliseconds=card.added_at)),
        }
        return Row(id=job.id, cells=cells, done=done, heard=heard, withdrawn=job.withdrawn)

    def decisions(self, records: Iterable[DecisionRecord], meetings: Mapping[str, Read]) -> Iterable[Row]:
        for record in records:
            shared, private = record.shared, record.private
            read = meetings.get(shared.meeting_id or "")
            link: Link | None = None
            if read:
                link = self._link(read.meeting, read.cards.get(shared.id), shared.decided_at)
            said_by = private.moment.speaker if private.moment else None
            yield Row(
                id=shared.id,
                cells={
                    "Decision": tidy(shared.choice) or tidy(shared.title),
                    "Why": tidy(shared.why),
                    "Who": tidy(private.confirmed_by or said_by or private.owner or ""),
                    "When": _day(shared.decided_at.astimezone(self.zone).date()),
                    "State": STATES[shared.status],
                    "Link": link or "",
                },
                withdrawn=shared.status not in COUNTS,
            )

    def meeting_url(self, meeting: str, card: str | None = None) -> str:
        query = {"meeting": meeting} | ({"card": card} if card else {})
        return f"{self.address}/board?{urlencode(query)}"

    def _link(self, meeting: Meeting, card: str | None, at: datetime) -> Link:
        """To the moment on the board. It says only when that was and in which meeting, and nothing of the talk."""
        at = at.astimezone(self.zone)
        return Link(
            text=f"{at.day} {at:%b %Y, %H:%M} · {tidy(meeting.title)}",
            url=self.meeting_url(meeting.id, card),
        )


def _day(day: date | None) -> str:
    return day.isoformat() if day else ""
