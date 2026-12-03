"""Bringing the agent into a Google Meet call, for a page and for the meeting room. `contracts/call.py` says how."""

from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.exceptions import HTTPException

from ...bus import Bus
from ...contracts.call import BringIn, CallState
from ...sound.call import NotNow, caller_of
from ..server import bus_of

router = APIRouter(prefix="/api/call")

type TheBus = Annotated[Bus, Depends(bus_of)]


@router.get("")
async def state(bus: TheBus) -> CallState:
    return caller_of(bus).state


@router.post("")
async def bring(wish: BringIn, bus: TheBus) -> CallState:
    """409, with the reason as `detail`, if the agent can't come now."""
    try:
        caller_of(bus).bring(wish)
    except NotNow as reason:
        raise HTTPException(409, str(reason)) from reason
    return caller_of(bus).state


@router.delete("/{request}")
async def stop(request: str, bus: TheBus) -> CallState:
    caller_of(bus).stop(request)
    return caller_of(bus).state
