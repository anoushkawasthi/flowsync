import asyncio
from datetime import date

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict

from ...notes.names import tidy
from ...tracker.rows import Job, Saved, read_saved

router = APIRouter(prefix="/api/project")


class ProjectJob(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    text: str
    due: date | None
    done: bool
    meeting: str
    meeting_title: str
    card: str


class Person(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str | None
    jobs: list[ProjectJob]


@router.get("/jobs")
async def jobs(request: Request) -> list[Person]:
    return people_of(await asyncio.to_thread(read_saved, None, {}, (), request.app.state.data))


def people_of(saved: Saved) -> list[Person]:
    newest_first = sorted(
        (job for meeting in saved.meetings.values() for job in meeting.jobs if not job.withdrawn),
        key=lambda job: (job.meeting.began_at, job.card.added_at, job.id),
        reverse=True,
    )
    groups: dict[str, list[Job]] = {}
    for job in newest_first:
        groups.setdefault(tidy(job.card.owner or "").casefold(), []).append(job)
    return [
        Person(name=tidy(group[0].card.owner or "") or None, jobs=[_shown(job) for job in _in_order(group)])
        for _, group in sorted(groups.items(), key=lambda item: (not item[0], item[0]))
    ]


def _in_order(jobs: list[Job]) -> list[Job]:
    open_jobs = sorted((job for job in jobs if not job.done), key=lambda job: (job.card.due is None, job.card.due))
    return open_jobs + [job for job in jobs if job.done]


def _shown(job: Job) -> ProjectJob:
    return ProjectJob(
        id=job.id,
        text=tidy(job.card.text),
        due=job.card.due,
        done=job.done,
        meeting=job.meeting.id,
        meeting_title=tidy(job.meeting.title),
        card=job.card.id,
    )
