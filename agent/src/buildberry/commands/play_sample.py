"""Play the sample meeting into the board, with no keys.

It runs the program by itself at the usual address, with none of the parts that hear, think or speak. What the sample
makes is kept in a temporary folder and deleted at the end, apart from real meetings and decisions.
"""

import asyncio
import signal
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated

import typer

from buildberry.bus import Bus
from buildberry.discover import Part
from buildberry.hub import sample
from buildberry.hub.engine import HubSettings
from buildberry.hub.server import serve
from buildberry.settings import SettingsError, load

TIME_TO_LOOK = 3
"""Seconds between the start of the program and the start of the meeting."""


def run(
    speed: Annotated[float, typer.Option(min=0.1, help="How many times faster than the meeting was.")] = 1,
) -> None:
    async def play(bus: Bus) -> None:
        await asyncio.sleep(TIME_TO_LOOK)
        await sample.play(bus, speed)

    signal.signal(signal.SIGTERM, signal.default_int_handler)  # so the folder goes, whichever way it's stopped
    with TemporaryDirectory(prefix="buildberry-sample-") as data:
        try:
            serve(load("hub", HubSettings), [Part("sample", play, sample.FEATURES)], Path(data))
        except SettingsError as problem:
            raise SystemExit(str(problem)) from None
