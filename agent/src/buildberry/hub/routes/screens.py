"""Pictures of the shared screen: taken from the meeting room, and shown to the pages. `screens/` says what's kept.

Only the room may send a picture. It sends the room's password in `X-Room-Key`, as `deploy/meet/room/hand.py` does,
and it's no browser, so it sends no `Origin`. A website can do neither.
"""

import hmac
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse

from ...bus import Bus
from ...contracts.events import Meeting, Screen, ScreenId
from ...places import data_folder
from ...screens.messages import ScreenArrived, SharingEnded, SharingGoesOn
from ...screens.pictures import NotAPicture, read
from ...screens.saved import ScreensSettings, picture_file, screens_of
from ...settings import load
from ..engine import Engine
from ..server import bus_of, engine_of

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api")

KEY_HEADER = "x-room-key"

type Running = Annotated[Engine, Depends(engine_of)]
type OnTheBus = Annotated[Bus, Depends(bus_of)]


def _room_key() -> bytes | None:
    """The password of the room's private view, which the room has too. None while there's no room."""
    try:
        return (data_folder("room") / "password").read_bytes().strip() or None
    except OSError:
        return None


def _from_the_room(request: Request) -> None:
    key, given = _room_key(), request.headers.get(KEY_HEADER, "").encode()
    if "origin" in request.headers or key is None or not hmac.compare_digest(given, key):
        log.warning("refused a picture of the screen that isn't from the room")
        raise HTTPException(403, "Only the meeting room sends pictures of the screen.")


def _call_on(engine: Engine) -> Meeting | None:
    """The Google Meet meeting that's on, if there is one."""
    on = next((one for one in engine.meetings() if one.length is None), None)
    return on if on is not None and on.mode == "meet" else None


async def _body(request: Request, most: int) -> bytes:
    if int(request.headers.get("content-length") or 0) > most:
        raise HTTPException(413, "The picture is too big.")
    data = bytearray()
    async for piece in request.stream():
        data += piece
        if len(data) > most:
            raise HTTPException(413, "The picture is too big.")
    return bytes(data)


@router.post("/screens", status_code=204)
async def take(request: Request, engine: Running, bus: OnTheBus) -> None:
    """A new picture of the shared screen, as JPEG or WebP."""
    _from_the_room(request)
    call = _call_on(engine)
    if call is None:
        raise HTTPException(409, "No Google Meet meeting is on.")
    settings = load("screens", ScreensSettings)
    picture = await _body(request, settings.biggest_bytes)
    try:
        kind, width, height = read(picture)
    except NotAPicture as problem:
        log.warning("refused a picture of the screen: %s", problem)
        raise HTTPException(415, "That's no JPEG or WebP picture.") from None
    if not (settings.smallest <= width <= settings.widest and settings.smallest <= height <= settings.tallest):
        log.warning("refused a picture of the screen that's %d by %d", width, height)
        raise HTTPException(422, f"A picture is up to {settings.widest} by {settings.tallest} pixels.")
    bus.publish(ScreenArrived(meeting=call.id, picture=picture, kind=kind, width=width, height=height))


@router.post("/screens/still", status_code=204)
async def still(request: Request, engine: Running, bus: OnTheBus) -> None:
    """The same screen is still shared."""
    _from_the_room(request)
    if call := _call_on(engine):
        bus.publish(SharingGoesOn(meeting=call.id))


@router.post("/screens/stopped", status_code=204)
async def stopped(request: Request, engine: Running, bus: OnTheBus) -> None:
    """Nobody shares a screen now."""
    _from_the_room(request)
    if call := _call_on(engine):
        bus.publish(SharingEnded(meeting=call.id))


@router.get("/meetings/{meeting}/screens")
async def of_meeting(meeting: str, engine: Running) -> list[Screen]:
    """Every saved picture of a meeting, the oldest first, as in the message `screen`."""
    if not any(one.id == meeting for one in engine.meetings()):
        raise HTTPException(404, "There's no such meeting.")
    return screens_of(meeting)


@router.api_route("/screens/{screen}", methods=["GET", "HEAD"])
async def picture(screen: ScreenId) -> FileResponse:
    """One picture."""
    found = picture_file(screen)
    if found is None:
        raise HTTPException(404, "There's no such picture.")
    path, media_type = found
    # No browser keeps a copy, or a deleted picture could still be seen.
    return FileResponse(path, media_type=media_type, headers={"Cache-Control": "no-store"})
