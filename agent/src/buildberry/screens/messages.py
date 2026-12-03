"""What `hub/routes/screens.py` tells this part on the bus. Nothing else sends or reads them, and no page sees them."""

from pydantic import Field

from ..contracts.base import MeetingId, Pattern
from .pictures import Kind


class ScreenArrived(Pattern):
    """A new picture of the shared screen, because it has changed. Sharing is on."""

    meeting: MeetingId
    picture: bytes = Field(repr=False)
    kind: Kind
    width: int
    height: int


class SharingGoesOn(Pattern):
    """The screen is still shared, and hasn't changed."""

    meeting: MeetingId


class SharingEnded(Pattern):
    """Nobody shares a screen any more, or the add-on can no longer tell which video it is."""

    meeting: MeetingId
