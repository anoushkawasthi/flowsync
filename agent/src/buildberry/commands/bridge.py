"""Carry the sound between a browser in a Google Meet call and the program.

The meeting room runs it by itself. It's only needed by hand for a browser that's in the call somewhere else. That
computer needs two sound devices of its own: one that the browser plays into, and one that the browser takes as its
microphone.
"""

import asyncio
import logging
from functools import partial
from pathlib import Path
from typing import Annotated

import typer

from buildberry.places import data_folder
from buildberry.sound.bridge import Bridge
from buildberry.sound.pulse import PulseEars, PulseMouth


def run(
    program: Annotated[str, typer.Option(help="The address of the program's pages.")],
    ears: Annotated[str, typer.Option(help="The sound source that has what the browser plays.")],
    mouth: Annotated[str, typer.Option(help="The sound sink that the browser's microphone hears.")],
    stream_file: Annotated[Path | None, typer.Option(help="Where it keeps which microphone it is.")] = None,
    status_file: Annotated[Path | None, typer.Option(help="Where it writes down how it's doing.")] = None,
) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s bridge: %(message)s")
    kept = stream_file or data_folder("bridge") / "stream.json"
    bridge = Bridge(program, partial(PulseEars, ears), partial(PulseMouth, mouth), kept, status_file)
    asyncio.run(bridge.run())
