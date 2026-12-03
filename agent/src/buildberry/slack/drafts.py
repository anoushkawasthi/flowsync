"""Decisions that wait for a press, and the events already handled. They're kept in a file, so a restart loses neither.

Each change is written at once, and before anything is awaited. So a second press finds the first one's change, and
the same event that comes again finds that it was seen.
"""

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ValidationError

from ..contracts.decision import RejectedOption
from ..places import data_folder

type Stage = Literal["waiting", "comparing", "asking", "saving", "done"]


class Older(BaseModel):
    """An older decision that the new one goes against."""

    record: str
    title: str
    reason: str


class Draft(BaseModel):
    id: str
    channel: str
    thread: str
    """The `ts` of the thread's first message."""
    message: str
    """The `ts` of the agent's message, which shows the draft and its buttons."""
    made_at: datetime
    title: str
    choice: str
    why: str
    rejected: tuple[RejectedOption, ...] = ()
    names: tuple[str, ...] = ()
    """Of everyone who wrote in the thread or was named in it. They're taken out of what's shared."""
    stage: Stage = "waiting"
    against: tuple[Older, ...] = ()
    saved_as: str | None = None


class Kept(BaseModel):
    drafts: dict[str, Draft] = {}
    seen: dict[str, datetime] = {}
    """The IDs of events that were handled, with when."""


class Drafts:
    def __init__(self, folder: Path | None = None) -> None:
        self._file = (folder or data_folder("slack")) / "drafts.json"
        try:
            self._kept = Kept.model_validate_json(self._file.read_bytes())
        except (FileNotFoundError, ValidationError):
            self._kept = Kept()
        for draft in self._kept.drafts.values():  # a restart came in between: its buttons work again
            if draft.stage in ("comparing", "saving"):
                draft.stage = "waiting"

    def get(self, name: str) -> Draft | None:
        return self._kept.drafts.get(name)

    def put(self, draft: Draft) -> None:
        self._kept.drafts[draft.id] = draft
        self._write()

    def is_new(self, event: str, now: datetime) -> bool:
        """Whether this event wasn't seen before. From now on it has been."""
        if event in self._kept.seen:
            return False
        self._kept.seen[event] = now
        self._write()
        return True

    def throw_away(self, before: datetime) -> None:
        """Drafts made before then, and what's known about events of that time."""
        kept = self._kept
        kept.drafts = {name: one for name, one in kept.drafts.items() if one.made_at >= before}
        kept.seen = {name: at for name, at in kept.seen.items() if at >= before}
        self._write()

    def _write(self) -> None:
        part = self._file.with_suffix(".part")
        part.write_text(json.dumps(self._kept.model_dump(mode="json"), ensure_ascii=False), encoding="utf-8")
        os.replace(part, self._file)
