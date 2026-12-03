"""What every pattern shares: the base class, the IDs and the clock.

Three rules hold everywhere.

1. Every field is always written. "Nothing" is `null` or an empty list, never a missing field.
   The one exception is `CardChanges`, where a missing field means "leave it as it is".
2. A field that isn't described here is refused, so a typing mistake shows up at once.
3. A pattern can't be changed once it's made. `model_copy(update=...)` makes a changed copy.
"""

from typing import Annotated, Any

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints


class Pattern(BaseModel):
    """The base of every shared pattern."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        json_schema_serialization_defaults_required=True,
    )


type Ms = Annotated[
    int,
    Field(
        ge=0,
        description="Milliseconds of sound since the meeting began, counted from the sound that arrived "
        "and never from a clock on the wall.",
    ),
]

type When = Annotated[
    AwareDatetime,
    Field(description="A calendar date and time with its time zone, for what a person reads as a date."),
]

type Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def _id(prefix: str, names: str) -> Any:
    return Field(
        pattern=rf"^{prefix}-[a-z0-9]+(-[a-z0-9]+)*$",
        max_length=80,
        description=f"Names {names}: `{prefix}-`, then small letters, digits and single hyphens.",
    )


type MeetingId = Annotated[str, _id("meeting", "a meeting")]
type SpeakerId = Annotated[str, _id("speaker", "one voice in one meeting")]
type LineId = Annotated[str, _id("line", "one line of talk in one meeting")]
type CardId = Annotated[str, _id("card", "one card on one meeting's board")]
type LinkId = Annotated[str, _id("link", "one link on one meeting's board")]
type DecisionId = Annotated[
    str, _id("decision", "a decision record, the same in every meeting and in the project's repo")
]
type ClipId = Annotated[str, _id("clip", "a piece of saved voice")]
type SuggestionId = Annotated[str, _id("suggestion", "a step the agent would like to make")]
type QuestionId = Annotated[str, _id("question", "one question the board asks, about an idea or about a new decision")]
type HandId = Annotated[str, _id("hand", "one raising of the agent's hand")]
type AnswerId = Annotated[str, _id("answer", "one answer of the agent")]
type PageId = Annotated[str, _id("page", "one open page, for as long as it stays open")]
type PlayId = Annotated[str, _id("play", "one stretch of sound the agent plays")]
type RequestId = Annotated[
    str,
    Field(
        min_length=1,
        max_length=64,
        description="Made up by the page for each thing it sends, such as a random UUID. The answer names "
        "it, and a request that arrives twice after a lost connection is carried out once.",
    ),
]
