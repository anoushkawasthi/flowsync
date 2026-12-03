"""Bringing the agent into a Google Meet call, and the meeting that starts once it's in.

A page asks for it with a `BringIn`, sent to `POST /api/call`. The program then has the agent's browser open the call
and press Meet's button to join, and starts the meeting when the browser is in the call. A page reads how far that is at
`GET /api/call`, as a `CallState`, until the meeting is on. From then on it follows the meeting as every page does.
`DELETE /api/call/<request>` stops it on the way.
"""

from typing import Annotated, Literal

from pydantic import Field, model_validator

from .base import MeetingId, Pattern, RequestId, Text

type CallLink = Annotated[
    str,
    Field(
        pattern=r"^https://meet\.google\.com/[a-z]{3}-[a-z]{4}-[a-z]{3}$",
        description="The link of one Google Meet call, written exactly like this. No other address is ever opened.",
    ),
]

type WayState = Literal["opening", "asking", "in_call", "problem"]

type CallProblem = Literal[
    "no_room",
    "no_browser",
    "signed_out",
    "refused",
    "not_let_in",
    "wrong_link",
    "no_way_in",
    "other_meeting",
    "not_started",
]


class BringIn(Pattern):
    """Bring the agent into this call, then start a meeting there."""

    request: RequestId
    call: CallLink
    title: Text
    people: tuple[Text, ...] = ()
    words: tuple[Text, ...] = Field(default=(), description="Special words to expect.")
    everyone_agreed: Literal[True] = Field(description="Somebody tapped that everyone agreed to be recorded.")


class OnTheWay(Pattern):
    """How far the agent is on its way into a call."""

    request: RequestId = Field(description="The `BringIn` it goes back to.")
    call: CallLink
    state: WayState = Field(
        description="`opening`: its browser opens the call. `asking`: somebody in the call has to let it in. "
        "`in_call`: it's in, and the meeting is about to start. `problem`: it isn't coming."
    )
    problem: CallProblem | None = Field(description="Set exactly when `state` is `problem`.")
    said: str = Field(description="What went wrong, in one plain line. Empty without a problem.")
    do: str = Field(description="What to do about it. Empty without a problem.")

    @model_validator(mode="after")
    def _says_its_problem(self) -> "OnTheWay":
        if (self.state == "problem") != (self.problem is not None):
            raise ValueError("`problem` is set exactly when `state` is `problem`")
        return self


class CallMeeting(Pattern):
    """The meeting that's on in a call."""

    meeting: MeetingId
    call: CallLink


class CallState(Pattern):
    way: OnTheWay | None = Field(
        description="The last `BringIn`, until its meeting is on or somebody stops it. One with a problem stays until "
        "the next `BringIn`."
    )
    on: CallMeeting | None = Field(
        description="Null if no meeting is on, if it isn't in Google Meet, or if its call isn't known."
    )
