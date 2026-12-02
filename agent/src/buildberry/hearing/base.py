"""What every way of hearing does: a speech service, or text that's known beforehand."""

from collections.abc import AsyncGenerator, AsyncIterator
from typing import Protocol

from ..contracts.events import Line
from ..sound.clock import Piece


class Hearing(Protocol):
    """Turns one meeting's sound into lines of live text."""

    fastest: float
    """How many times faster than it was spoken it can take sound: 1 for a service that only does live sound."""

    def hear(self, pieces: AsyncIterator[Piece]) -> AsyncGenerator[Line]:
        """Read the sound until it ends, and give each line again as more of it is heard.

        - **The end.** It ends after the sound has ended and the last line has been given as settled. A connection that
          drops is its own business: the pieces it hasn't read wait for it.
        - **Times** are the meeting's, as in `Piece.at`. A service's own times go through a `ServiceClock`.
        - **Jumps.** Where `Piece.at` jumps, sound was lost or listening was paused.
        - **Text** is in English letters, also where Hindi was spoken.
        - **IDs.** A line keeps its ID until it's settled, and no other line of the meeting has it, also if the program
          was stopped in between. The same goes for a speaker's ID: the hub adds the ones it hasn't seen.
        """
        ...
