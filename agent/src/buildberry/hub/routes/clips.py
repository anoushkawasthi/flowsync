"""The voice clips of decisions, and the deleting of a meeting's voices."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from ...bus import Bus
from ...contracts.base import ClipId
from ...contracts.events import ScreenShown
from ...moments.clips import clip_file
from ...moments.forget import delete_voices
from ...screens.saved import delete_screens
from ..engine import Engine
from ..server import bus_of, engine_of

router = APIRouter(prefix="/api")


@router.api_route("/clips/{clip}", methods=["GET", "HEAD"])
async def clip(clip: ClipId) -> FileResponse:
    """A clip to play, as WAV. A browser can ask for a part of it, so it can be wound back and forward."""
    path = clip_file(clip)
    if not path.is_file():
        raise HTTPException(404, "There's no such clip.")
    # No browser keeps a copy, or a deleted voice could still be heard.
    return FileResponse(path, media_type="audio/wav", headers={"Cache-Control": "no-store"})


@router.delete("/meetings/{meeting}/voices", status_code=204)
async def voices(
    meeting: str, engine: Annotated[Engine, Depends(engine_of)], bus: Annotated[Bus, Depends(bus_of)]
) -> None:
    """Delete a meeting's sound, clips and pictures of shared screens at once. Its text, board and records stay."""
    found = {one.id: one for one in engine.meetings()}.get(meeting)
    if found is None:
        raise HTTPException(404, "There's no such meeting.")
    if found.length is None:
        raise HTTPException(409, "The meeting is still on. End it first.")
    delete_voices(meeting, engine.records().values())
    for screen in delete_screens(meeting):  # so that open pages take it away too
        bus.publish(ScreenShown(at=None, screen=screen.model_copy(update={"cards": ()})))
    engine.voices_deleted(meeting)
