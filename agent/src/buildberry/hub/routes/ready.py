"""The ready check, for a page. `sound/ready.py` says what's in it."""

from typing import Annotated

from fastapi import APIRouter, Depends

from ...bus import Bus
from ...contracts.events import ServiceHealth
from ...sound.ready import check
from ...sound.socket import line_of
from ..engine import Engine
from ..server import bus_of, engine_of

router = APIRouter(prefix="/api")


@router.get("/ready")
async def ready(
    bus: Annotated[Bus, Depends(bus_of)], engine: Annotated[Engine, Depends(engine_of)]
) -> list[ServiceHealth]:
    """What a meeting needs, one line each. It's ready when nothing is `down`. It tries the keys, so ask it rarely."""
    health = engine.health()
    return await check(line_of(bus), health.server, health.services)
