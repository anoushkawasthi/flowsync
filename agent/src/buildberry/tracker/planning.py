from datetime import UTC, datetime
from typing import Literal
from weakref import WeakKeyDictionary

from pydantic import BaseModel, ConfigDict

from ..bus import Bus
from ..hub.engine import HubSettings
from ..settings import SettingsError, load
from .keeper import TrackerSettings
from .part import make_writer
from .sheet import PLANNING_UPGRADE, Sheet, SheetProblem, find_place

type PlanningReason = Literal["setup", "script", "network"]

_WHAT_TO_DO: dict[PlanningReason, str] = {
    "setup": "No planning doc is set up. Run `buildberry tracker` and follow the setup steps.",
    "script": PLANNING_UPGRADE,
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
        place = find_place()
        if place is None:
            raise PlanningProblem("setup")
        try:
            writer = make_writer(load("tracker", TrackerSettings), load("hub", HubSettings))
            at = idea.said_at if idea.said_at.tzinfo is not None else idea.said_at.replace(tzinfo=UTC)
            note = {
                "id": idea.id,
                "text": idea.text,
                "who": idea.who,
                "day": at.astimezone(writer.zone).date().isoformat(),
                "url": writer.meeting_url(idea.meeting) if idea.meeting else None,
            }
            async with Sheet(place) as sheet:
                return await sheet.add_idea(note)
        except SettingsError:
            raise PlanningProblem("setup") from None
        except SheetProblem as problem:
            match problem.kind:
                case "old_script":
                    raise PlanningProblem("script") from None
                case "setup" | "address" | "private" | "secret":
                    raise PlanningProblem("setup") from None
                case _:
                    raise PlanningProblem("network") from None


_PLANS: WeakKeyDictionary[Bus, Planning] = WeakKeyDictionary()


def planning_of(bus: Bus) -> Planning:
    if bus not in _PLANS:
        _PLANS[bus] = Planning()
    return _PLANS[bus]
