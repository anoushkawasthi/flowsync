"""What was saved: meetings and decisions, in the same patterns as on the live connection."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from ...contracts.decision import DecisionRecord
from ...contracts.events import Meeting, Snapshot
from ..engine import Engine
from ..server import engine_of

router = APIRouter(prefix="/api")

type Running = Annotated[Engine, Depends(engine_of)]


@router.get("/meetings")
async def meetings(engine: Running) -> list[Meeting]:
    """Every meeting, the newest first."""
    return engine.meetings()


@router.get("/meetings/{meeting}")
async def meeting(meeting: str, engine: Running) -> Snapshot:
    """One meeting with everything in it."""
    found = engine.meeting(meeting)
    if found is None:
        raise HTTPException(404, "There's no such meeting.")
    return found


@router.get("/decisions")
async def decisions(engine: Running) -> list[DecisionRecord]:
    """Every decision record, the newest first."""
    return list(reversed(engine.records().values()))


@router.get("/decisions/{decision}")
async def decision(decision: str, engine: Running) -> DecisionRecord:
    """One decision record."""
    found = engine.records().get(decision)
    if found is None:
        raise HTTPException(404, "There's no such decision.")
    return found
