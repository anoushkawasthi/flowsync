"""Look up the project's GitHub progress or jobs from saved meetings.

Progress uses --repo or the repo in project.toml. Its optional key comes from GITHUB_TOKEN, GH_TOKEN, or gh auth token.
Jobs uses saved meetings, or a labeled sample when none are saved. Both lookups only read.
"""

import asyncio
import os
import shutil
import subprocess
from enum import StrEnum
from typing import TYPE_CHECKING, Annotated

import typer

from buildberry.settings import SettingsError

if TYPE_CHECKING:
    from buildberry.tracker.rows import Saved


class What(StrEnum):
    progress = "progress"
    jobs = "jobs"


def run(
    what: Annotated[What, typer.Argument(help="Look up progress or jobs.")],
    repo: Annotated[
        str, typer.Option(help="For progress: owner/name or the clone address. Defaults to project.toml.")
    ] = "",
    days: Annotated[int, typer.Option(min=1, max=30, help="For progress: days to look back.")] = 7,
    who: Annotated[str, typer.Option(help="For jobs: show only this person's jobs.")] = "",
    done: Annotated[bool, typer.Option("--done", help="For jobs: include done jobs too.")] = False,
) -> None:
    try:
        text = asyncio.run(_progress(repo, days) if what is What.progress else _jobs(who, done))
    except SettingsError as error:
        text = str(error)
    print(text)


async def _progress(repo: str, days: int) -> str:
    from buildberry.lookups.progress import Progress, ProgressAsked, project_repo

    async with Progress(repo or project_repo(), _token()) as progress:
        return await progress.run(ProgressAsked(days=days))


async def _jobs(who: str, done: bool) -> str:
    from buildberry.lookups import jobs

    asked = jobs.JobsAsked(who=who or None, open_only=not done)
    saved = await jobs.read()
    if saved.meetings:
        return jobs.say(saved, asked)
    return "No meeting is saved on this machine, so these are the jobs of the made-up sample meeting.\n" + jobs.say(
        _sample(), asked
    )


def _sample() -> "Saved":
    from pydantic import TypeAdapter

    from buildberry.contracts.events import Meeting
    from buildberry.contracts.replay import Replay
    from buildberry.contracts.steps import Step
    from buildberry.hub.sample import SAMPLE
    from buildberry.hub.state import State
    from buildberry.tracker.rows import Saved, read_meeting

    meeting = Meeting.model_validate_json((SAMPLE / "meeting.json").read_bytes())
    steps = TypeAdapter(list[Step]).validate_json((SAMPLE / "steps.json").read_bytes())
    saved = read_meeting(State(meeting=meeting, steps=steps, replay=Replay(steps)))
    return Saved(latest=meeting.id, meetings={meeting.id: saved}, records={})


def _token() -> str:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
    if token or not (gh := shutil.which("gh")):
        return token
    try:
        found = subprocess.run([gh, "auth", "token"], capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return found.stdout.strip() if found.returncode == 0 else ""
