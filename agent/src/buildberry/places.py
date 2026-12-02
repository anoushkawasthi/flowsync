"""Where things are: the repo this program runs from, and the folder for what must stay out of it."""

import os
from pathlib import Path

AGENT = Path(__file__).resolve().parents[2]
REPO = AGENT.parent
CONTRACTS = REPO / "contracts"
SETTINGS = AGENT / "settings"
PROMPTS = AGENT / "prompts"


def data_folder(*parts: str) -> Path:
    """A folder for private files, made if it isn't there: voices, the text of calls, Claude traces.

    They live in `~/buildberry-data`, or in the folder that `BUILDBERRY_DATA` names.
    """
    named = os.environ.get("BUILDBERRY_DATA")
    top = Path(named) if named else Path.home() / "buildberry-data"
    top.mkdir(mode=0o700, parents=True, exist_ok=True)  # closed to other users, and so is everything in it
    folder = top.joinpath(*parts)
    folder.mkdir(parents=True, exist_ok=True)
    return folder
