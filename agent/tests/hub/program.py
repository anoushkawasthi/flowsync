"""The real program in a process of its own, with one part that switches everything on and does nothing."""

import asyncio

from buildberry.bus import Bus
from buildberry.contracts.events import Feature
from buildberry.discover import Part
from buildberry.hub.engine import HubSettings
from buildberry.hub.server import serve
from buildberry.settings import load

FEATURES: tuple[Feature, ...] = ("table", "final_question", "ask", "hand", "voice")


async def nothing(bus: Bus) -> None:
    await asyncio.Event().wait()


if __name__ == "__main__":
    serve(load("hub", HubSettings), [Part("nothing", nothing, FEATURES)])
