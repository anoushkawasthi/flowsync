"""How the meeting room is doing: the container with the agent's browser, which `buildberry room` starts.

The room says it at `/health`, on this computer only. The bridge, `hand.py` and the private view fill in these patterns
there, and the program reads them.
"""

from pathlib import Path

from pydantic import BaseModel


class BridgeStatus(BaseModel):
    """What the bridge writes down every second."""

    program: bool
    """It's connected to the program."""
    meeting: bool
    """A meeting in Google Meet is on."""
    sound: bool
    """The program takes the call's sound from it."""
    problem: str
    """Why the program doesn't, in plain words."""


class HandStatus(BaseModel):
    """What the add-on in the browser says about Google Meet's button for the hand."""

    button: bool
    """It's on the page."""
    works: bool
    """False if Meet's hand stayed as it was after the button was pressed."""


class RoomStatus(BaseModel):
    chrome: bool
    screen: bool
    bridge: BridgeStatus | None
    """None if the bridge doesn't run."""
    speaker: bool
    """Chrome plays into the speaker that the agent hears."""
    microphone: bool
    """Chrome has the microphone open that the agent speaks into."""
    quiet_seconds: float
    """How long nothing at all has come out of Chrome."""
    hand: HandStatus | None = None
    """None if the add-on doesn't run, as when no page of Google Meet is open."""

    @property
    def works(self) -> bool:
        return self.chrome and self.screen and self.bridge is not None


def write(file: Path, what: BaseModel) -> None:
    """Write it down so that nobody ever reads half of it."""
    new = file.with_name(f"{file.name}.new")
    new.write_text(what.model_dump_json())
    new.replace(file)
