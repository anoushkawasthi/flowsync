import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from ...desk import Asked, AskLimited, AskUnavailable, Desk, Reply
from ...notes.names import tidy
from ...tracker.rows import Job, Saved, read_saved
from ..engine import Engine
from ..server import engine_of


@asynccontextmanager
async def _running(app: FastAPI) -> AsyncIterator[None]:
    app.state.desk = Desk(app.state.data)
    yield


router = APIRouter(prefix="/api/project", lifespan=_running)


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


@router.post("/ask")
async def ask(asked: Asked, request: Request, engine: Annotated[Engine, Depends(engine_of)]) -> Reply:
    desk: Desk = request.app.state.desk
    try:
        return await desk.ask(asked, engine.records())
    except AskLimited as error:
        raise HTTPException(429, str(error)) from error
    except AskUnavailable as error:
        raise HTTPException(503, str(error)) from error


def people_of(saved: Saved) -> list[Person]:
    newest_first = sorted(
        (job for meeting in saved.meetings.values() for job in meeting.jobs if not job.withdrawn),
        key=lambda job: (job.meeting.began_at, job.card.added_at, job.id),
        reverse=True,
    )
    newest: dict[tuple[str, str], Job] = {}
    for job in newest_first:
        newest.setdefault((tidy(job.card.text).casefold(), tidy(job.card.owner or "").casefold()), job)
    groups: dict[str, list[Job]] = {}
    for (_, owner), job in newest.items():
        groups.setdefault(owner, []).append(job)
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
