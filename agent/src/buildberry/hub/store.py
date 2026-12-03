"""Everything the hub keeps, in one SQLite file in the data folder.

A change is written in one piece, before anybody hears of it. So when the program is stopped, however suddenly, the
file holds everything that a page has been shown. Only a power cut can take the last seconds, because the file isn't
forced onto the disk each time: that can take long on a busy server, and the meeting's sound would have to wait.

A store belongs to the thread that opened it.
"""

import fcntl
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import IO

from pydantic import BaseModel

from ..contracts.decision import DecisionRecord
from ..contracts.events import (
    Answer,
    ConflictQuestion,
    FinalQuestion,
    Gap,
    Hand,
    Line,
    Meeting,
    Refused,
    Speaker,
    Suggestion,
)
from ..contracts.replay import Replay
from ..contracts.steps import Step
from ..places import data_folder
from .state import AnsweredConflict, State, Switches

TABLES = """
CREATE TABLE IF NOT EXISTS meetings (
    number INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, meeting TEXT NOT NULL, switches TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS steps (
    meeting TEXT NOT NULL, number INTEGER NOT NULL, step TEXT NOT NULL, PRIMARY KEY (meeting, number)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS things (
    number INTEGER PRIMARY KEY, meeting TEXT NOT NULL, kind TEXT NOT NULL, id TEXT NOT NULL, thing TEXT NOT NULL,
    UNIQUE (meeting, kind, id)
);
CREATE TABLE IF NOT EXISTS records (
    number INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, record TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS requests (id TEXT PRIMARY KEY, at TEXT NOT NULL, refused TEXT) WITHOUT ROWID;
"""

THINGS: dict[str, type[BaseModel]] = {
    "speakers": Speaker,
    "named": Speaker,
    "lines": Line,
    "gaps": Gap,
    "suggestions": Suggestion,
    "questions": FinalQuestion,
    "conflict_questions": ConflictQuestion,
    "answered_conflicts": AnsweredConflict,
    "hands": Hand,
    "answers": Answer,
}
"""The parts of a `State` that are kept one by one, by their name there."""

KEEP_REQUESTS = timedelta(days=1)
"""A page that was away for longer than this starts over, and sends nothing again."""


_OPENING = threading.Lock()
"""One thread at a time opens a store. SQLite doesn't wait for another one while a new file is switched to WAL."""


class StoreInUse(Exception):
    """Another copy of the program is writing to this data folder."""


class Store:
    def __init__(self, folder: Path | None = None) -> None:
        self._folder = folder or data_folder("hub")
        self._lock: IO[str] | None = None
        with _OPENING:
            self._file = sqlite3.connect(self._folder / "hub.sqlite3", isolation_level=None)
            self._file.execute("PRAGMA journal_mode = WAL")
            self._file.execute("PRAGMA synchronous = NORMAL")
            self._file.execute("PRAGMA secure_delete = ON")  # what's deleted is overwritten, and not only left out
            self._file.executescript(TABLES)

    def claim(self) -> None:
        """Be the only one who writes, until it's closed or the program stops."""
        lock = (self._folder / "lock").open("w")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            lock.close()
            raise StoreInUse(
                f"Another copy of the program uses {self._folder}. Stop it, or name another data folder in "
                "BUILDBERRY_DATA."
            ) from None
        self._lock = lock
        self._file.execute("DELETE FROM requests WHERE at < ?", [(datetime.now(UTC) - KEEP_REQUESTS).isoformat()])

    def close(self) -> None:
        self._file.close()
        if self._lock is not None:
            self._lock.close()

    # Reading

    def meetings(self) -> list[Meeting]:
        """Every meeting, the newest first."""
        rows = self._file.execute("SELECT meeting FROM meetings ORDER BY number DESC")
        return [Meeting.model_validate_json(meeting) for (meeting,) in rows]

    def latest(self) -> State:
        """The newest meeting. An empty state if there's none."""
        row = self._file.execute("SELECT id FROM meetings ORDER BY number DESC LIMIT 1").fetchone()
        return (self.load(row[0]) if row else None) or State()

    def load(self, meeting: str) -> State | None:
        """One meeting with everything in it, or None if there's no such meeting."""
        row = self._file.execute("SELECT meeting, switches FROM meetings WHERE id = ?", [meeting]).fetchone()
        if row is None:
            return None
        state = State(meeting=Meeting.model_validate_json(row[0]), switches=Switches.model_validate_json(row[1]))
        for (step,) in self._file.execute("SELECT step FROM steps WHERE meeting = ? ORDER BY number", [meeting]):
            state.steps.append(Step.model_validate_json(step))
        state.replay = Replay(state.steps)
        things = self._file.execute("SELECT kind, id, thing FROM things WHERE meeting = ? ORDER BY number", [meeting])
        for kind, name, thing in things:
            getattr(state, kind)[name] = THINGS[kind].model_validate_json(thing)
        state.agent = state.at_rest
        times = (
            [step.at for step in state.steps[-1:]]
            + [line.end for line in state.lines.values()]
            + [gap.end for gap in state.gaps.values()]
        )
        state.clock = max([*times, (state.meeting.length if state.meeting else None) or 0])
        return state

    def records(self) -> dict[str, DecisionRecord]:
        """Every decision record by its ID, the oldest first."""
        rows = self._file.execute("SELECT id, record FROM records ORDER BY number")
        return {name: DecisionRecord.model_validate_json(record) for name, record in rows}

    def request(self, name: str) -> tuple[bool, Refused | None]:
        """Whether this request was dealt with before, and the refusal if it was refused."""
        row = self._file.execute("SELECT refused FROM requests WHERE id = ?", [name]).fetchone()
        return row is not None, Refused.model_validate_json(row[0]) if row and row[0] else None

    # Writing

    @contextmanager
    def in_one_piece(self) -> Iterator[None]:
        """Everything written inside is kept, or nothing is."""
        self._file.execute("BEGIN IMMEDIATE")
        try:
            yield
            self._file.execute("COMMIT")
        except BaseException:
            if self._file.in_transaction:
                self._file.execute("ROLLBACK")
            raise

    def save(self, before: State, after: State) -> None:
        """Write what's different in `after`."""
        meeting = after.meeting
        if meeting is None:
            return
        if before.meeting is None or before.meeting.id != meeting.id:
            before = State()
        if before.meeting != meeting or before.switches != after.switches:
            self._file.execute(
                "INSERT INTO meetings (id, meeting, switches) VALUES (?, ?, ?)"
                " ON CONFLICT (id) DO UPDATE SET meeting = excluded.meeting, switches = excluded.switches",
                [meeting.id, meeting.model_dump_json(), after.switches.model_dump_json()],
            )
        for step in after.steps[len(before.steps) :]:
            self._file.execute("INSERT INTO steps VALUES (?, ?, ?)", [meeting.id, step.number, step.model_dump_json()])
        for kind in THINGS:
            old: dict[str, BaseModel] = getattr(before, kind)
            new: dict[str, BaseModel] = getattr(after, kind)
            for name, thing in new.items():
                if old.get(name) is not thing:
                    self._file.execute(
                        "INSERT INTO things (meeting, kind, id, thing) VALUES (?, ?, ?, ?)"
                        " ON CONFLICT (meeting, kind, id) DO UPDATE SET thing = excluded.thing",
                        [meeting.id, kind, name, thing.model_dump_json()],
                    )
            for name in old.keys() - new.keys():
                self._file.execute(
                    "DELETE FROM things WHERE meeting = ? AND kind = ? AND id = ?", [meeting.id, kind, name]
                )

    def save_record(self, record: DecisionRecord) -> None:
        self._file.execute(
            "INSERT INTO records (id, record) VALUES (?, ?) ON CONFLICT (id) DO UPDATE SET record = excluded.record",
            [record.shared.id, record.model_dump_json()],
        )

    def clear_out(self) -> None:
        """Take what was deleted out of the files too. SQLite would do it some time later."""
        self._file.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()

    def remember(self, request: str, refused: Refused | None = None) -> None:
        """Note that a request was dealt with."""
        self._file.execute(
            "INSERT INTO requests VALUES (?, ?, ?)",
            [request, datetime.now(UTC).isoformat(), refused.model_dump_json() if refused else None],
        )
