import asyncio
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from ..notes.names import tidy
from ..tracker.rows import Job, Saved, read_saved
from .words import MOST, Section, plain, quoted, write


class JobsAsked(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    who: str | None = Field(default=None, description="Assignee's name or first name. Null for everybody's jobs.")
    open_only: bool = Field(default=True, description="Only unfinished jobs. False includes done jobs too.")


async def read(folder: Path | None = None) -> Saved:
    return await asyncio.to_thread(read_saved, None, {}, (), folder)


async def run(asked: JobsAsked, *, folder: Path | None = None) -> str:
    return say(await read(folder), asked)


def say(saved: Saved, asked: JobsAsked) -> str:
    if not saved.meetings:
        return "No meeting is saved yet, so there are no jobs."
    count = len(saved.meetings)
    meetings = f"{count} {'meeting' if count == 1 else 'meetings'}"
    ordered = sorted(
        (job for meeting in saved.meetings.values() for job in meeting.jobs if not job.withdrawn),
        key=lambda job: (job.meeting.began_at, job.card.added_at, job.id),
        reverse=True,
    )
    if not ordered:
        return f"There are no jobs in {meetings}."

    newest: dict[tuple[str, str], tuple[Job, str]] = {}
    for job in ordered:
        owner = tidy(job.card.owner or "")
        newest.setdefault((tidy(job.card.text).casefold(), owner.casefold()), (job, owner))
    named = list(newest.values())
    who = tidy(asked.who or "")
    if who:
        matching = [(job, owner) for job, owner in named if _matches(who, owner)]
        if not matching:
            return _not_found(who, named)
        named = matching
        owners = {owner for _, owner in named}
        if len(owners) == 1:
            who = owners.pop()

    shown = [(job, owner) for job, owner in named if not asked.open_only or not job.done]
    if not shown:
        head = f"{plain(who)} has no open jobs." if who else f"There are no open jobs in the {meetings}."
        return f"{head} {len(named)} {'is' if len(named) == 1 else 'are'} done."

    label = "open jobs" if asked.open_only else "jobs"
    head = f"{plain(who)}'s {label}" if who else f"{label.capitalize()} from {meetings}"
    lines = []
    for job, owner in shown:
        due = f"due {job.card.due}" if job.card.due else "no due date"
        status = "done" if job.done else "open"
        lines.append(f"{plain(owner) or 'nobody yet'}, {due}, {status}: {quoted(job.card.text)}")
    return write(f"{head}: {len(shown)}.", (Section("", tuple(lines)),))


def _matches(who: str, owner: str) -> bool:
    wanted, name = who.casefold(), owner.casefold()
    first, _, rest = wanted.partition(" ")
    given, _, surname = name.partition(" ")
    return wanted == name or (first == given and not (rest and surname))


def _not_found(who: str, named: list[tuple[Job, str]]) -> str:
    people = {owner.casefold(): owner for _, owner in reversed(named) if owner}
    head = f"Nobody called {quoted(who)} has a job."
    if not people:
        return f"{head} No jobs are assigned yet."
    names = tuple(plain(people[name]) for name in sorted(people))
    label = "The people with jobs are:"
    text = f"{head} {label} {', '.join(names)}."
    return text if len(text) <= MOST else write(head, (Section(label, names),))
