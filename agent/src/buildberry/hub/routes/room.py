"""The way to the meeting room's private view, for a page. `deploy/meet/README.md` says what that is."""

from fastapi import APIRouter
from starlette.responses import RedirectResponse

from ...settings import load
from ...sound.ready import SoundSettings

router = APIRouter(prefix="/api")


@router.get("/room")
async def room() -> RedirectResponse:
    """Goes on to the address where people open the private view. It asks for the password there."""
    return RedirectResponse(load("sound", SoundSettings).room_address)
