"""The decision record: what a team chose, why, and the moment it was said.

A record has two halves. `SharedDecision` is saved as one JSON file per decision in the project's own repo, in
`.buildberry/decisions/<id>.json`. `PrivateDecision` holds names, words and voices. It's kept in the server's
data folder and shown on the site, and it never goes into a repo.
"""

from datetime import date
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from .base import ClipId, DecisionId, MeetingId, Ms, Pattern, Text, When

DECISIONS_FOLDER = ".buildberry/decisions"

type DecisionStatus = Annotated[
    Literal["idea", "final", "replaced", "needs_another_look", "withdrawn"],
    Field(
        description="`idea`: talked about, not settled. `final`: a person settled it. `replaced`: a newer "
        "decision took its place. `needs_another_look`: something it rests on has changed. `withdrawn`: "
        "it no longer counts, and nothing took its place."
    ),
]

type Comparison = Annotated[
    Literal["below", "at_most", "exactly", "at_least", "above"],
    Field(description="For dates and versions, `below` means earlier and `above` means later."),
]


class RejectedOption(Pattern):
    """Something the team considered and turned down."""

    option: Text = Field(description="What was turned down, such as `Redis`.")
    why: str = Field(description="The reason that was given. Empty if nobody gave one.")


class NumberCheck(Pattern):
    """The condition holds while a number in the project compares this way."""

    kind: Literal["number"] = "number"
    what: Text = Field(description="What is counted, such as `users`.")
    comparison: Comparison
    value: float


class DateCheck(Pattern):
    """The condition holds while today's date compares this way."""

    kind: Literal["date"] = "date"
    comparison: Comparison
    value: date


class VersionCheck(Pattern):
    """The condition holds while the version of a package in the project compares this way."""

    kind: Literal["version"] = "version"
    what: Text = Field(description="The package's name, such as `next`.")
    comparison: Comparison
    value: Text = Field(description="The version to compare with, such as `16.0.0`.")


type ConditionCheck = Annotated[NumberCheck | DateCheck | VersionCheck, Field(discriminator="kind")]


class Condition(Pattern):
    """Something that has to stay true for the decision to stay right."""

    text: Text = Field(description="The condition in words, such as `while we have under 1,000 users`.")
    check: ConditionCheck | None = Field(
        default=None, description="The same thing for a computer to check, or null if only a person can tell."
    )


class Covers(Pattern):
    """The part of the project a decision is about."""

    files: tuple[Text, ...] = Field(
        default=(),
        description="Paths from the top of the repo. `*` stands for any name and `**` for any folders.",
    )
    areas: tuple[Text, ...] = Field(default=(), description="Parts in plain words, such as `login`.")


class SharedDecision(Pattern):
    """The half that goes into the project's repo. No people's names, spoken words or voices belong in it."""

    id: DecisionId
    title: Text = Field(description="A few words, such as `Sessions in Postgres`.")
    choice: Text = Field(description="What was chosen, in one sentence.")
    why: str = Field(description="The reason that was given. Empty if nobody gave one.")
    rejected: tuple[RejectedOption, ...] = ()
    status: DecisionStatus
    conditions: tuple[Condition, ...] = ()
    covers: Covers = Field(default=Covers())
    replaces: tuple[DecisionId, ...] = Field(default=(), description="Older decisions this one took the place of.")
    replaced_by: DecisionId | None = Field(
        default=None, description="The decision that took its place. Set exactly when `status` is `replaced`."
    )
    depends_on: tuple[DecisionId, ...] = Field(default=(), description="Decisions this one only makes sense with.")
    conflicts_with: tuple[DecisionId, ...] = Field(
        default=(), description="Decisions that still count and that this one goes against."
    )
    decided_at: When = Field(
        description="When the team decided it. For an idea, when the team said it was only an idea."
    )
    meeting_id: MeetingId | None = Field(
        description="The meeting it was decided in, or null if it was written by hand."
    )

    @model_validator(mode="after")
    def _links_make_sense(self) -> Self:
        if (self.status == "replaced") != (self.replaced_by is not None):
            raise ValueError("`replaced_by` is set exactly when `status` is `replaced`")
        if self.id in {*self.replaces, self.replaced_by, *self.depends_on, *self.conflicts_with}:
            raise ValueError("a decision can't link to itself")
        return self


class DecisionMoment(Pattern):
    """The moment the decision was said, and where to hear it."""

    words: Text = Field(description="The exact words, in the language and letters they were heard in.")
    speaker: str | None = Field(description="Who said them, or null if the voice has no name.")
    start: Ms = Field(description="When the words start in the meeting's sound.")
    end: Ms = Field(description="When the words end.")
    clip: ClipId | None = Field(description="The voice clip, which starts a little earlier and ends later.")
    clip_start: Ms | None = Field(
        default=None,
        description="Where in the meeting's sound the clip begins. Set together with `clip`, and null whenever "
        "`clip` is null. It's also null for a clip that was saved without it.",
    )
    no_clip: Literal["being_cut", "no_sound", "failed", "deleted"] | None = Field(
        description="Why there's no clip, so the page can say so. Set exactly when `clip` is null."
    )

    @model_validator(mode="after")
    def _holds_together(self) -> Self:
        if self.end <= self.start:
            raise ValueError("a moment ends after it starts")
        if (self.clip is None) != (self.no_clip is not None):
            raise ValueError("`no_clip` is set exactly when `clip` is null")
        if self.clip is None and self.clip_start is not None:
            raise ValueError("`clip_start` is null when `clip` is null")
        return self


class PrivateDecision(Pattern):
    """The half that stays on the server."""

    owner: str | None = Field(default=None, description="Who looks after it.")
    confirmed_by: str | None = Field(
        default=None,
        description="Who settled it, or null if it was tapped on a page that doesn't know who is using it.",
    )
    moment: DecisionMoment | None = Field(default=None, description="Null when it was typed and never said aloud.")
    thread: str | None = Field(
        default=None,
        description="The address of the Slack thread it was decided in, from `chat.getPermalink`, or null.",
    )
    sheet: str | None = Field(
        default=None, description="The address of the team's Google Sheet it was written in, or null."
    )


class DecisionRecord(Pattern):
    """A whole decision record. Only `shared` is ever written into the project's repo."""

    shared: SharedDecision
    private: PrivateDecision = Field(default=PrivateDecision())
