"""The recordings that can be played into a new meeting."""

from fastapi import APIRouter

from ...sound.part import recordings

router = APIRouter(prefix="/api")


@router.get("/recordings")
async def names() -> list[str]:
    """The names that `start_meeting` takes in `recording`, the test dialogue first."""
    return list(recordings())
