"""The board and the steps that build it.

A board is never saved or sent as something to overwrite. It's always the result of playing its steps in order, so
every change has an author, can be undone, and can be replayed. `replay.py` does the playing and holds the rules
about who may do what.
"""

from datetime import date
from typing import Annotated, Any, Literal, Self

from pydantic import ConfigDict, Field, SerializerFunctionWrapHandler, model_serializer, model_validator

from .base import CardId, DecisionId, LineId, LinkId, Ms, Pattern, Text

type CardKind = Annotated[
    Literal["idea", "question", "option", "reason", "decision", "job"],
    Field(
        description="`idea`: suggested, not settled. `question`: something to answer. `option`: one possible "
        "answer. `reason`: why or why not. `decision`: settled by a person. `job`: something somebody has to "
        "do. When a person settles an idea or an option, its kind changes to `decision`."
    ),
]

type CardStatus = Annotated[
    Literal["open", "done", "final", "replaced", "needs_another_look"],
    Field(
        description="Questions and jobs are `open` or `done`. Decisions are `final`, `replaced` or "
        "`needs_another_look`. Ideas, options and reasons have no status."
    ),
]

type RefusedBecause = Annotated[
    Literal["not_found", "already_there", "not_allowed", "locked", "changed_since", "not_valid", "not_now"],
    Field(
        description="`not_found`: it names something that doesn't exist. `already_there`: that ID is taken. "
        "`not_allowed`: only a person may do it. `locked`: a person has edited the card. `changed_since`: a "
        "later step has to be undone first. `not_valid`: it doesn't make sense. `not_now`: not at this "
        "moment, such as ending a meeting when none is on."
    ),
]

type LinkKind = Annotated[
    Literal["replaces", "depends_on", "conflicts_with", "answers", "supports", "rejects"],
    Field(description="Read it as a sentence: the `source` card replaces, answers or rejects the `target`."),
]

STATUSES: dict[str, tuple[str, ...]] = {
    "idea": (),
    "question": ("open", "done"),
    "option": (),
    "reason": (),
    "decision": ("final", "replaced", "needs_another_look"),
    "job": ("open", "done"),
}
"""The statuses each kind of card can have. A card starts with the first one."""


class Author(Pattern):
    """Who made a step. A step a person orders aloud is that person's, even though the agent carries it out."""

    kind: Literal["mulberry", "person"]
    name: str | None = Field(
        default=None, description="The person's name, or null for the agent and for a person nobody named."
    )

    @model_validator(mode="after")
    def _only_people_have_names(self) -> Self:
        if self.kind == "mulberry" and self.name is not None:
            raise ValueError("only a person has a name here")
        return self


class Place(Pattern):
    """Where a card's top left corner is, in the board's own units, which zooming doesn't change."""

    x: float
    y: float


class Card(Pattern):
    """One card as the board shows it now."""

    id: CardId
    kind: CardKind
    text: Text
    status: CardStatus | None
    parent: CardId | None = Field(description="The card this one belongs under, or null.")
    owner: str | None = Field(description="Who looks after it.")
    due: date | None = Field(description="The day a job should be done by.")
    place: Place | None = Field(
        description="Null until somebody puts it somewhere. The board then finds it a free spot, and no other "
        "card moves."
    )
    record: DecisionId | None = Field(
        description="The decision record this card stands for. It also brings a decision from an earlier "
        "meeting onto the board."
    )
    author: Author = Field(description="Who added it.")
    added_at: Ms
    lines: tuple[LineId, ...] = Field(description="The lines of talk it came from, oldest first.")
    locked: bool = Field(
        description="True once a person has added it, edited it, withdrawn it or undone a step on it. Moving "
        "it doesn't count. The agent's changes to a locked card become suggestions."
    )
    withdrawn: str | None = Field(
        description="Why it was withdrawn, or null while it counts. A withdrawn card is struck through and "
        "stays on the board."
    )

    @model_validator(mode="after")
    def _status_fits_the_kind(self) -> Self:
        allowed = STATUSES[self.kind]
        if self.status not in (allowed or (None,)):
            raise ValueError(f"a card of kind `{self.kind}` can't have the status `{self.status}`")
        if self.parent == self.id:
            raise ValueError("a card can't be its own parent")
        return self


class CardLink(Pattern):
    """One link between two cards as the board shows it now."""

    id: LinkId
    kind: LinkKind
    source: CardId
    target: CardId
    author: Author
    withdrawn: str | None = Field(description="Why it was withdrawn, or null while it counts.")

    @model_validator(mode="after")
    def _two_cards(self) -> Self:
        if self.source == self.target:
            raise ValueError("a link joins two different cards")
        return self


class Board(Pattern):
    """The whole board after its last step."""

    last_step: int = Field(ge=0, description="The number of the last step in it. 0 is the empty board.")
    cards: tuple[Card, ...] = Field(default=(), description="In the order they were added.")
    links: tuple[CardLink, ...] = Field(default=(), description="In the order they were added.")


class AddCard(Pattern):
    """Puts a new card on the board. A question or job starts as `open` and a decision as `final`."""

    op: Literal["add"] = "add"
    card: CardId = Field(description="A new ID, made up by whoever asks for the step.")
    kind: CardKind
    text: Text
    parent: CardId | None = None
    owner: str | None = None
    due: date | None = None
    place: Place | None = None
    record: DecisionId | None = None


_UNSET: Any = None


def _no_field_is_required(schema: dict[str, Any]) -> None:
    schema.pop("required", None)
    schema["minProperties"] = 1
    for field in schema["properties"].values():
        field.pop("default", None)


class CardChanges(Pattern):
    """The fields of a card that change. A missing field stays as it is, and `null` empties it."""

    model_config = ConfigDict(json_schema_extra=_no_field_is_required)

    kind: CardKind = _UNSET
    text: Text = _UNSET
    status: CardStatus | None = None
    parent: CardId | None = None
    owner: str | None = None
    due: date | None = None
    place: Place | None = None
    record: DecisionId | None = None

    @model_validator(mode="after")
    def _changes_something(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("name at least one field to change")
        return self

    @model_serializer(mode="wrap")
    def _only_what_changes(self, write: SerializerFunctionWrapHandler) -> Any:
        return {name: value for name, value in write(self).items() if name in self.model_fields_set}


class ChangeCard(Pattern):
    """Changes some fields of one card."""

    op: Literal["change"] = "change"
    card: CardId
    changes: CardChanges


class LinkCards(Pattern):
    """Links two cards."""

    op: Literal["link"] = "link"
    link: LinkId = Field(description="A new ID, made up by whoever asks for the step.")
    kind: LinkKind
    source: CardId
    target: CardId


class Withdraw(Pattern):
    """Strikes through one card or link. Nothing is ever removed."""

    op: Literal["withdraw"] = "withdraw"
    target: CardId | LinkId
    why: Text


class Undo(Pattern):
    """Reverses one earlier step, which may itself be an undo. The earlier step stays in the list.

    An added card or link is withdrawn, a withdrawn one comes back, and changed fields get their old values.
    It's refused if a later step has changed the same fields: that one has to be undone first.
    """

    op: Literal["undo"] = "undo"
    step: int = Field(ge=1, description="The number of the step to reverse.")


type StepAction = Annotated[AddCard | ChangeCard | LinkCards | Withdraw | Undo, Field(discriminator="op")]


class Step(Pattern):
    """One change to the board."""

    number: int = Field(ge=1, description="1 for a meeting's first step, then one more each time, no gaps.")
    at: Ms
    author: Author
    lines: tuple[LineId, ...] = Field(
        default=(), description="The lines of talk it came from. Empty for a step made by hand."
    )
    action: StepAction
