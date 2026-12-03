from datetime import datetime
from typing import Literal
from weakref import WeakKeyDictionary

from pydantic import BaseModel, ConfigDict

from ..bus import Bus
from .sheet import find_place

type PlanningReason = Literal["setup", "script", "network"]

_WHAT_TO_DO: dict[PlanningReason, str] = {
    "setup": "No planning doc is set up. Run `buildberry tracker` and follow the setup steps.",
    "script": "The sheet's script can't save ideas yet. Run `buildberry tracker` and follow the upgrade steps.",
    "network": "Google couldn't confirm the idea was saved. Try again in a moment.",
}


class Idea(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    text: str
    who: str | None = None
    said_at: datetime
    meeting: str | None = None


class PlanningProblem(Exception):
    def __init__(self, kind: PlanningReason) -> None:
        super().__init__(_WHAT_TO_DO[kind])
        self.kind = kind


class Planning:
    async def add(self, idea: Idea) -> str:
        if find_place() is None:
            raise PlanningProblem("setup")
        raise PlanningProblem("script")


_PLANS: WeakKeyDictionary[Bus, Planning] = WeakKeyDictionary()


def planning_of(bus: Bus) -> Planning:
    if bus not in _PLANS:
        _PLANS[bus] = Planning()
    return _PLANS[bus]
