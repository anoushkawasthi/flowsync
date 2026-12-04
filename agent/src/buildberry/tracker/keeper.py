"""Keeps the team's sheet the same as the board, and tells the hub what people tick and decide in it.

It works out again and again what each row should say, and sends the rows that aren't so yet. What has arrived is noted
next to the other private files. So what couldn't be sent is sent later, also after a restart, and sending a row twice
changes nothing, because the script finds it by its ID.
"""

import asyncio
import hashlib
import logging
import os
import time
from collections import Counter
from contextlib import suppress
from datetime import date
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError

from ..bus import Bus
from ..claude import Claude, ClaudeError
from ..contracts.base import Pattern
from ..contracts.events import ServiceHealth, StepMade
from ..contracts.inside import MeetingEnded, MeetingStarted, RecordSaved
from ..hub.ticks import JobTicked, JobTickTaken
from ..notes.saving import SaveFailed, Saver
from ..places import data_folder
from ..settings import Settings, SettingsError
from .choose import Choice, choose
from .rows import Job, Read, Writer, read_saved
from .sheet import Claim, Lists, Place, Row, Sheet, SheetAnswer, SheetProblem
from .typed import Typed, make_record, save

log = logging.getLogger(__name__)

TAKEN: tuple[type[Pattern], ...] = (MeetingStarted, MeetingEnded, StepMade, RecordSaved, JobTickTaken)

TOGETHER = 0.5
"""Seconds from a change until it's sent. Whatever else changes in that time goes with it."""

FIRST_PAUSE, LONGEST_PAUSE = 5.0, 60.0
"""Seconds until it's tried again. Each pause is twice as long as the one before."""

EVERY = ""
"""In place of a meeting's ID: every meeting."""

AT_ONCE = 20
"""So many rows are sent together. Google stops a script that runs too long."""

STILL = 60.0
"""Seconds that the dropdowns have to stay the same until jobs are looked at again for them. Somebody may be typing."""

SAVE_SECONDS = 15.0
"""So long the hub may take to save a typed decision. After that it's tried again."""

MOST_TRIES = 3
"""So often Claude is asked about the same words, if no usable reply comes."""


class TrackerSettings(Settings):
    timezone: str
    address: str
    meeting_seconds: float = Field(gt=0)
    other_seconds: float = Field(gt=0)


class Chosen(BaseModel):
    """What was picked for a job, and from which words and dropdowns."""

    mark: str
    choice: Choice


class Notes(BaseModel):
    """What's known about one sheet. It's kept in a file."""

    since: str | None = None
    """The meeting that was the latest when the sheet was connected. Its jobs are the first."""
    sent: dict[str, str] = {}
    """The mark of each row as it arrived. It's empty while nobody knows whether it did."""
    people: set[str] = set()
    """Who was added to the dropdown."""
    chosen: dict[str, Chosen] = {}
    delivered: dict[str, date | None] = {}
    """The day each job was done, or null if that was before the sheet was connected."""
    heard: dict[str, bool] = {}
    """Ticks that the board has, and that the sheet doesn't know were heard."""
    left: dict[str, bool] = {}
    """Ticks on rows that are no job any more. They stay as they are."""
    typed: dict[str, Typed] = {}
    """Decisions from the sheet that aren't done with, by their ID."""


def health(state: str, note: str = "") -> ServiceHealth:
    """A sheet that can't be reached is `slow`, as `down` is for what keeps a meeting from working."""
    return ServiceHealth.model_validate({"name": "tracker", "label": "The team's sheet", "state": state, "note": note})


class Keeper:
    def __init__(self, bus: Bus, claude: Claude, place: Place, settings: TrackerSettings, writer: Writer) -> None:
        self._bus = bus
        self._claude = claude
        self._place = place
        self._settings = settings
        self._writer = writer
        self._news = asyncio.Event()
        self._on = False
        self._latest: str | None = None
        self._read: dict[str, Read] = {}
        """The meetings as they were read last."""
        self._changed: set[str] | None = {EVERY}
        """The meetings to read again, which may be none if only a decision is new. None if nothing has changed."""
        self._jobs: dict[str, Job] = {}
        self._decisions: dict[str, Row] = {}
        self._lists = Lists()
        self._lists_from = 0.0
        self._notes = Notes()
        self._file: Path | None = None
        """Where the notes are kept. It's None until the sheet has said which one it is."""
        self._at = 0
        self._tries: Counter[str] = Counter()
        self._choosing: asyncio.Task[None] | None = None
        self._told: ServiceHealth | None = None
        self._people: frozenset[str] = frozenset()
        self._saver = Saver(bus, SAVE_SECONDS, {})
        self._saving: asyncio.Task[None] | None = None

    def take(self, message: Pattern) -> None:
        """Note what has changed. What has to be done about it is done in `run`."""
        match message:
            case MeetingStarted():
                self._on, self._latest = True, message.meeting.id
                self._note_change(message.meeting.id)
            case MeetingEnded():
                self._on = False
            case StepMade():  # always in the latest meeting
                self._note_change(self._latest or EVERY)
            case RecordSaved():
                self._saver.take(message)
                self._note_change()
            case JobTickTaken():
                if message.taken:
                    self._notes.heard[f"{message.tick.meeting}/{message.tick.card}"] = message.tick.done
                self._note_change(message.tick.meeting)

    def _note_change(self, *meetings: str) -> None:
        self._changed = (self._changed or set()).union(meetings)
        self._news.set()

    async def run(self) -> None:
        """Keep the sheet up to date until it's cancelled."""
        pause = FIRST_PAUSE
        try:
            async with Sheet(self._place) as sheet:
                while True:
                    self._news.clear()
                    try:
                        await self._sync(sheet)
                    except Exception as problem:
                        if not isinstance(problem, SheetProblem):
                            log.exception("the sheet couldn't be brought up to date")
                        self._tell(health("slow", _note(problem)))
                        await asyncio.sleep(pause)
                        pause = min(pause * 2, LONGEST_PAUSE)
                    else:
                        pause = FIRST_PAUSE
                        self._tell(health("ok"))
                        self._start_choosing()
                        self._start_saving()
                        await self._wait()
        finally:
            for task in (self._choosing, self._saving):
                if task:
                    task.cancel()

    async def _wait(self) -> None:
        with suppress(TimeoutError):
            async with asyncio.timeout(self._settings.meeting_seconds if self._on else self._settings.other_seconds):
                await self._news.wait()
                await asyncio.sleep(TOGETHER)

    def _tell(self, now: ServiceHealth) -> None:
        if now != self._told:
            self._told = now
            self._bus.publish(now)
            if now.state == "slow":
                log.warning("the team's sheet can't be used: %s", now.note)

    # What's sent

    async def _sync(self, sheet: Sheet) -> None:
        """Send what isn't in the sheet yet, and read the ticks at least once."""
        if self._file is None:
            answer = await sheet.send(self._now())
            await self._open(answer.sheet)
            self._hear(answer)
        await self._look()
        while True:
            jobs, decisions = self._unsent()
            people = self._new_people()
            claims = tuple(Claim(id=name, row=one.row) for name, one in self._notes.typed.items() if not one.has_row)
            self._notes.sent |= {row.id: "" for row in (*jobs, *decisions)}
            if jobs or decisions:
                self._save()
            answer = await sheet.send(self._now(), jobs, decisions, people, claims)
            for row in (*jobs, *decisions):
                self._notes.sent[row.id] = _mark(row)
                if row.heard is not None and self._notes.heard.get(row.id) == row.heard:
                    del self._notes.heard[row.id]
            self._notes.people |= set(people)
            self._hear(answer)
            new = self._hear_typed(answer, claims)
            if jobs or decisions or people or answer.ticks or claims or new:
                self._save()
            if not new and not any(self._unsent()):
                return

    def _unsent(self) -> tuple[tuple[Row, ...], tuple[Row, ...]]:
        """The next rows to send: jobs first."""
        jobs = [row for job in self._jobs.values() if self._is_unsent(row := self._row(job))]
        decisions = [row for row in self._decisions.values() if self._is_unsent(row)]
        return tuple(jobs[:AT_ONCE]), tuple(decisions[: max(0, AT_ONCE - len(jobs))])

    def _is_unsent(self, row: Row) -> bool:
        if row.id not in self._notes.sent:
            return not row.withdrawn
        return row.heard is not None or self._notes.sent[row.id] != _mark(row)

    def _row(self, job: Job) -> Row:
        notes = self._notes
        chosen = notes.chosen.get(job.id)
        return self._writer.job(
            job,
            chosen.choice if chosen else Choice(),
            notes.delivered.get(job.id),
            job.done if job.is_one else notes.left.get(job.id, False),
            notes.heard.get(job.id),
        )

    def _new_people(self) -> tuple[str, ...]:
        read = self._read.get(self._latest or "")
        return tuple(name for name in (read.people if read else ()) if name not in self._notes.people)

    async def _look(self) -> None:
        """Read what the hub has saved, if it has changed."""
        if self._changed is None:
            return
        changed, self._changed = self._changed, None
        known = {} if EVERY in changed else {name: self._read[name] for name in self._read.keys() - changed}
        try:
            saved = await asyncio.to_thread(read_saved, self._notes.since, known, frozenset(self._notes.sent))
        except BaseException:
            self._note_change(*changed)
            raise
        self._take_over(saved.latest, saved.meetings)
        self._people = saved.people
        self._saver.records = saved.records | self._saver.records
        self._decisions = {row.id: row for row in self._writer.decisions(saved.records.values(), saved.meetings)}

    def _take_over(self, latest: str | None, meetings: dict[str, Read]) -> None:
        self._latest, self._read = self._latest or latest, meetings
        self._jobs |= {job.id: job for read in meetings.values() for job in read.jobs}
        for job in self._jobs.values():
            if not job.done:
                self._notes.delivered.pop(job.id, None)
            elif job.id not in self._notes.delivered:
                self._notes.delivered[job.id] = self._writer.today()

    # What's heard

    def _hear(self, answer: SheetAnswer) -> None:
        if answer.lists != self._lists:
            self._lists, self._lists_from = answer.lists, time.monotonic()
        for tick in answer.ticks:
            job = self._jobs.get(tick.id)
            if job is None or self._notes.heard.get(job.id) == tick.done:  # the sheet just doesn't know it yet
                continue
            if not job.is_one:
                self._notes.left[job.id] = self._notes.heard[job.id] = tick.done
            elif job.done == tick.done:
                self._notes.heard[job.id] = tick.done
            else:
                self._bus.publish(JobTicked(meeting=job.meeting.id, card=job.card.id, done=tick.done))

    # What people decide in the sheet

    def _hear_typed(self, answer: SheetAnswer, claims: tuple[Claim, ...]) -> bool:
        """Note which rows have their ID, and make records of new ones. Whether there are any that need an ID now."""
        typed = self._notes.typed
        if claims:
            if answer.version < 3:  # somebody put the old script back
                return False
            for claim in claims:
                if claim.id in answer.claimed:
                    typed[claim.id].has_row = True
                else:  # the row was changed meanwhile, so the next look finds it as it is then
                    del typed[claim.id]
            return False
        people = {*self._people, *answer.lists.assigned_to}.union(*(read.people for read in self._read.values()))
        for row in answer.typed:
            try:
                record = make_record(row, answer.url, people, {*self._saver.records, *typed}, self._writer.zone)
            except ValidationError:
                log.exception("a decision in the sheet can't be saved")
                continue
            typed[record.shared.id] = Typed(row=row, record=record)
        return any(not one.has_row for one in typed.values())

    def _start_saving(self) -> None:
        if self._saving is None or self._saving.done():
            self._saving = asyncio.create_task(self._save_typed())

    async def _save_typed(self) -> None:
        tried: set[str] = set()
        while ready := [name for name, one in self._notes.typed.items() if one.has_row and name not in tried]:
            name = ready[0]
            tried.add(name)
            try:
                await save(self._notes.typed[name], self._saver, self._claude)
            except SaveFailed as problem:
                log.warning("a decision from the sheet wasn't saved, and it's tried again: %s", problem)
                continue
            except Exception:
                log.exception("%s from the sheet couldn't be saved", name)
                continue
            del self._notes.typed[name]
            self._save()

    # What people said about product, team and priority

    def _start_choosing(self) -> None:
        if self._choosing is None or self._choosing.done():
            self._choosing = asyncio.create_task(self._choose())

    async def _choose(self) -> None:
        """Ask about each job of the latest meeting whose words or dropdowns are new."""
        for job in list(self._jobs.values()):
            lists = self._lists
            mark = _hash(job.given.for_claude(lists))
            chosen = self._notes.chosen.get(job.id)
            if (
                job.meeting.id != self._latest
                or job.withdrawn
                or not job.given.lines
                or not (lists.product or lists.team or lists.priority)
                or (chosen and (chosen.mark == mark or time.monotonic() - self._lists_from < STILL))
                or self._tries[mark] >= MOST_TRIES
            ):
                continue
            self._tries[mark] += 1
            try:
                choice = await choose(self._claude, job.given, lists)
            except (ClaudeError, SettingsError) as problem:
                log.warning("nothing was picked for %s: %s", job.id, problem)
                continue
            self._notes.chosen[job.id] = Chosen(mark=mark, choice=choice)
            self._save()
            if choice != (chosen.choice if chosen else Choice()):
                self._news.set()

    # What's kept

    async def _open(self, sheet: str) -> None:
        """Read what's known about this sheet. If it's new, its jobs start with the latest meeting."""
        file = data_folder("tracker") / f"{_hash(sheet)}.json"
        is_new = not file.exists()
        with suppress(OSError, ValidationError):
            self._notes = Notes.model_validate_json(file.read_bytes())
        if is_new:
            saved = await asyncio.to_thread(read_saved, "", {}, ())
            self._notes.since = saved.latest
            done = (job for read in saved.meetings.values() for job in read.jobs if job.done)
            self._notes.delivered = {job.id: None for job in done}
        self._file = file
        self._save()

    def _save(self) -> None:
        assert self._file is not None
        new = self._file.with_suffix(".new")
        new.write_text(self._notes.model_dump_json(), encoding="utf-8")
        os.replace(new, self._file)

    def _now(self) -> int:
        self._at = max(self._at + 1, time.time_ns() // 1_000_000)
        return self._at


def _note(problem: Exception) -> str:
    return str(problem) if isinstance(problem, SheetProblem) else "Something went wrong. It's tried again."


def _mark(row: Row) -> str:
    return _hash(row.model_dump_json(exclude={"heard"}))


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]
