"""Messages that stay inside the program, between parts that don't import each other.

They travel on the bus, next to the ones in `events.py`. No page ever sees them, so they aren't turned into JSON or
TypeScript files.
"""

from pydantic import Field

from .base import AnswerId, LineId, Ms, Pattern
from .decision import DecisionRecord
from .events import Meeting
from .steps import Author, StepAction


class MeetingStarted(Pattern):
    """A meeting is on. Sound starts to arrive after this."""

    meeting: Meeting


class MeetingEnded(Pattern):
    """The meeting is over and its last line has been heard."""

    meeting: Meeting


class SoundReached(Pattern):
    """The meeting's sound has arrived up to here, so this is the time now, even while nobody talks.

    The source of the sound publishes it, at most once for each second of sound. It may jump forward, such as when kept
    sound catches up after a lost connection, and it never goes back.
    """

    at: Ms


class StepsProposed(Pattern):
    """A part asks the hub for steps. The hub makes all of them, or none if one is refused.

    The agent's step on a locked card isn't refused: it becomes a suggestion, and the others are made.
    """

    author: Author
    lines: tuple[LineId, ...] = Field(description="The lines of talk they came from.")
    actions: tuple[StepAction, ...] = Field(min_length=1)


class RecordWritten(Pattern):
    """A part wrote a decision record, or changed one. The hub saves it and then sends `RecordSaved`."""

    record: DecisionRecord


class RecordSaved(Pattern):
    """The hub saved a decision record. Parts that act on records wait for this."""

    record: DecisionRecord


class AnswerPiece(Pattern):
    """The next few words of an answer while it's still being written. They may be spoken at once.

    `AnswerGiven` with the same ID always follows, and its text is exactly the pieces put together.
    """

    answer: AnswerId
    text: str = Field(min_length=1)
