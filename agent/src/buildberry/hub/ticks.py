"""A job that somebody ticks outside the board, such as in the team's sheet.

A page's `StepRequest` is always about the meeting that's shown now. A tick may be about an earlier one, where another
card can have the same ID, so it names the meeting.
"""

from ..contracts.base import CardId, MeetingId, Pattern


class JobTicked(Pattern):
    """Somebody marked a job as done, or as open again. The hub makes it a person's step, if it isn't so already."""

    meeting: MeetingId
    card: CardId
    done: bool


class JobTickTaken(Pattern):
    """What the hub did with a `JobTicked`."""

    tick: JobTicked
    taken: bool
    """False if there's no such job any more. Nothing was changed then."""
