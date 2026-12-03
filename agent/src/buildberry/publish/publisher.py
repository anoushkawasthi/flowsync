"""Knows which decisions are still to be saved in the project's repo, and tries until they are.

What has been saved is noted next to the clone. So after a restart, the records that are different from that are the
ones still to be saved, however the program was stopped. A file that somebody edits in the repo stays as it is until
its decision changes.
"""

import asyncio
import hashlib
import json
import logging
import os
from collections.abc import Container, Iterable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import ValidationError

from ..bus import Bus
from ..contracts.decision import DecisionRecord
from ..contracts.events import ServiceHealth
from ..hub.store import Store
from ..notes.names import People
from ..notes.words import people_in
from ..places import data_folder
from ..settings import SettingsError, load
from .repo import ProjectSettings, Repo, RepoProblem
from .shared import for_the_repo, ids_in, people_named

log = logging.getLogger(__name__)

TOGETHER = 2.0
"""Seconds from a change until it's saved. Whatever else changes in that time goes into the same commit."""

FIRST_PAUSE, LONGEST_PAUSE = 5.0, 30.0
"""Seconds until it's tried again. Each pause is twice as long as the one before."""

MOST_PUSHES = 10
"""So often others may be faster before it's a problem."""

type State = Literal["ok", "slow", "down", "off"]


def health(state: State, note: str = "") -> ServiceHealth:
    return ServiceHealth(name="publish", label="Decisions in the project", state=state, note=note)


def before_start() -> ServiceHealth:
    """What's known while the program isn't running."""
    try:
        settings = load("project", ProjectSettings)
    except SettingsError as problem:
        return health("down", str(problem))
    if not settings.repo:
        note = "Final decisions aren't saved in a repo. To switch it on, write the repo's address into"
        return health("off", f"{note} agent/settings/project.toml.")
    return health("off", f"{settings.repo} is tried when the program starts.")


@dataclass(frozen=True)
class _File:
    text: str
    counts: bool
    """Whether it's a decision that's worth a new file, and not one that was undone."""
    named: frozenset[str]
    """The IDs in it that have somebody's name in them."""

    @property
    def mark(self) -> str:
        return hashlib.sha256(self.text.encode()).hexdigest()


class Publisher:
    def __init__(self, bus: Bus, store: Store, settings: ProjectSettings) -> None:
        self._bus = bus
        self._store = store
        place = hashlib.sha256(f"{settings.repo} {settings.branch}".encode()).hexdigest()[:16]
        folder = data_folder("publish", place)
        self._saved_file = folder / "saved.json"
        self._saved = _read(self._saved_file)
        """What was saved of each decision, as the mark of its file."""
        self._repo = Repo(settings, folder / "clone")
        self._files: dict[str, _File] = {}
        self._new = asyncio.Event()
        self._told: ServiceHealth | None = None
        self._take(store.records().values())

    def take(self, record: DecisionRecord) -> None:
        """Note that a decision is new or has changed."""
        self._take([record])
        self._new.set()

    async def run(self) -> None:
        """Save what's there to save, now and whenever something changes."""
        pause = FIRST_PAUSE
        is_open = False
        while True:
            self._new.clear()
            try:
                if not is_open:
                    await self._repo.open()
                    is_open = True
                await self._save()
            except Exception as problem:
                if not isinstance(problem, RepoProblem):
                    log.exception("the decisions couldn't be saved in the project")
                is_open = False
                note = str(problem) if isinstance(problem, RepoProblem) else "Something went wrong with the clone."
                self._tell_problem(note)
                with suppress(TimeoutError):
                    async with asyncio.timeout(pause):
                        await self._new.wait()
                        await asyncio.sleep(TOGETHER)
                self._tell_problem(note)
                pause = min(pause * 2, LONGEST_PAUSE)
            else:
                pause = FIRST_PAUSE
                self._tell_saved()
                await self._new.wait()
                await asyncio.sleep(TOGETHER)

    def _take(self, records: Iterable[DecisionRecord]) -> None:
        """Make the files. The names in a meeting are read once for all of its records."""
        everywhere = {person for meeting in self._store.meetings() for person in meeting.people}
        in_meeting: dict[str | None, set[str]] = {None: set()}
        for record in records:
            try:
                self._files[record.shared.id] = self._file_of(record, everywhere, in_meeting)
            except ValidationError:
                log.exception("%s can't be saved in the project", record.shared.id)

    def _file_of(self, record: DecisionRecord, everywhere: set[str], in_meeting: dict[str | None, set[str]]) -> _File:
        meeting = record.shared.meeting_id
        if meeting not in in_meeting:
            state = self._store.load(meeting or "")
            in_meeting[meeting] = people_in(state) if state else set()
        people = People(everywhere | in_meeting[meeting] | people_named(record))
        shared = for_the_repo(record, people)
        return _File(
            text=shared.model_dump_json(indent=2) + "\n",
            counts=shared.status not in ("idea", "withdrawn"),
            named=frozenset(filter(people.are_in_id, ids_in(shared))),
        )

    def _unsaved(self) -> dict[str, _File]:
        there: Container[str] = self._saved if self._repo.decisions is None else self._repo.decisions
        return {
            name: file
            for name, file in self._files.items()
            if self._saved.get(name) != file.mark and (file.counts or name in there)
        }

    def _held_back(self, unsaved: Iterable[str]) -> list[str]:
        """Those that would be the first to put somebody's name into the repo. An ID can't be changed any more."""
        there: Container[str] = self._saved if self._repo.decisions is None else self._repo.decisions
        return [name for name in unsaved if any(one not in there for one in self._files[name].named)]

    async def _save(self) -> None:
        for _ in range(MOST_PUSHES):
            unsaved = self._unsaved()
            for name in self._held_back(unsaved):
                del unsaved[name]
            if not unsaved:
                return
            if await self._repo.save({name: file.text for name, file in unsaved.items()}):
                self._saved |= {name: file.mark for name, file in unsaved.items()}
                _write(self._saved_file, self._saved)
                log.info("saved in the project: %s", ", ".join(unsaved))
                return
        raise RepoProblem("Others push to the project's repo all the time.")

    # What the board is told

    def _tell_problem(self, note: str) -> None:
        waiting = len(self._unsaved())
        if waiting:
            what = "1 decision waits" if waiting == 1 else f"{waiting} decisions wait"
            note += f" {what} here until it works again. It's tried again and again."
        self._tell(health("down", note))

    def _tell_saved(self) -> None:
        held_back = self._held_back(self._unsaved())
        if held_back:
            note = f"Not saved, because somebody's name is in its ID: {', '.join(held_back)}."
            self._tell(health("slow", f"{note} Withdraw it, and add it again without the name."))
        else:
            self._tell(health("ok"))

    def _tell(self, now: ServiceHealth) -> None:
        if now != self._told:
            self._told = now
            self._bus.publish(now)


def _read(path: Path) -> dict[str, str]:
    """Without a good file everything is compared with the repo again, which does no harm."""
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return saved if isinstance(saved, dict) else {}


def _write(path: Path, saved: dict[str, str]) -> None:
    new = path.with_suffix(".new")
    new.write_text(json.dumps(saved, indent=2), encoding="utf-8")
    os.replace(new, path)
