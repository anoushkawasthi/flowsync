"""Start or stop the meeting room, which is the agent's browser for Google Meet.

`start` builds the room and starts it, and `stop` takes it away. The browser's sign-in stays. `restart` is for a room
that doesn't work, also in the middle of a meeting. `link` prints the address of its private view with the password, so
use it only where nobody else sees the screen.
"""

import os
import secrets
import subprocess
from enum import StrEnum
from pathlib import Path
from typing import Annotated
from urllib.parse import quote

import typer

from buildberry.hub.engine import HubSettings
from buildberry.hub.server import ADDRESS
from buildberry.places import REPO, data_folder
from buildberry.settings import SettingsError, load
from buildberry.sound.ready import SoundSettings

COMPOSE = {
    "start": ("up", "--detach", "--build", "--wait", "room"),
    "stop": ("rm", "--stop", "--force", "room"),
    "restart": ("restart", "room"),
}


class Do(StrEnum):
    start = "start"
    stop = "stop"
    restart = "restart"
    link = "link"


def run(do: Annotated[Do, typer.Argument(help="What to do with the room.")]) -> None:
    try:
        hub, sound = load("hub", HubSettings), load("sound", SoundSettings)
    except SettingsError as problem:
        raise SystemExit(str(problem)) from None
    folder = data_folder("room")
    if do is Do.link:
        print(f"{sound.room_address}/#{quote(_password(folder), safe='')}")
        return
    _password(folder)
    for name in ("profile", "bridge"):
        (folder / name).mkdir(mode=0o700, exist_ok=True)
    values = {
        "ROOM_DATA": str(folder),
        "ROOM_PORT": str(sound.room_port),
        "ROOM_PROGRAM": f"http://{ADDRESS}:{hub.port}",
        "ROOM_UID": str(os.getuid()),
        "ROOM_GID": str(os.getgid()),
    }
    # Other containers of the product can be in the same project. These commands only touch the room.
    project = {"COMPOSE_PROJECT_NAME": os.environ.get("COMPOSE_PROJECT_NAME", "buildberry")}
    try:
        done = subprocess.run(
            ("docker", "compose", *COMPOSE[do]), cwd=REPO / "deploy", env=os.environ | project | values
        )
    except FileNotFoundError:
        raise SystemExit("It needs Docker, which isn't installed here.") from None
    if done.returncode:
        raise SystemExit(
            f"Docker couldn't do that. `docker logs {project['COMPOSE_PROJECT_NAME']}-room-1` may say why."
        )
    if do is Do.start:
        print(f"\nThe room is running. Its private view is at {sound.room_address}")
        print("`uv run buildberry room link` prints that address with the password.")


def _password(folder: Path) -> str:
    """The private view's password, made the first time. Only the owner can read the file."""
    file = folder / "password"
    if not file.exists():
        with open(os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as new:
            new.write(secrets.token_urlsafe(18))
    return file.read_text().strip()
