"""Plays steps into a board, and says no to a step that isn't allowed.

This is the only place that knows what a step does. The hub uses it for the live board, and pages are sent the
cards and links that came out, so they never have to work it out themselves.
"""

from collections.abc import Iterable, Mapping, Set
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from .decision import SharedDecision
from .steps import (
    STATUSES,
    AddCard,
    Author,
    Board,
    Card,
    CardLink,
    ChangeCard,
    LinkCards,
    RefusedBecause,
    Step,
    StepAction,
    Undo,
    Withdraw,
)

UNDONE = "Undone"
"""The reason a card or link shows when the step that added it was undone."""


class StepRefused(Exception):
    """A step that can't be made. The board is the same as before it was tried."""

    def __init__(self, because: RefusedBecause, message: str) -> None:
        super().__init__(message)
        self.because: RefusedBecause = because


@dataclass(frozen=True)
class Touched:
    """The cards and links a step changed, as they are after it."""

    cards: tuple[Card, ...] = ()
    links: tuple[CardLink, ...] = ()


@dataclass(frozen=True)
class _Edit:
    """One field of one card or link, before and after a step. Undoing a step is putting `before` back."""

    target: str
    field: str
    before: Any
    after: Any


class Replay:
    """A board and the steps that made it."""

    def __init__(self, steps: Iterable[Step] = ()) -> None:
        self._cards: dict[str, Card] = {}
        self._links: dict[str, CardLink] = {}
        self._steps: list[Step] = []
        self._edits: list[tuple[_Edit, ...]] = []
        for step in steps:
            self.apply(step)

    @property
    def board(self) -> Board:
        return Board(last_step=len(self._edits), cards=tuple(self._cards.values()), links=tuple(self._links.values()))

    @property
    def next_number(self) -> int:
        return len(self._edits) + 1

    def copy(self) -> "Replay":
        """The same board, to try several steps on. Keep the copy if all of them work, and drop it if one doesn't."""
        copy = Replay()
        copy._cards, copy._links = dict(self._cards), dict(self._links)
        copy._steps, copy._edits = list(self._steps), list(self._edits)
        return copy

    def last_step_on(self, target: str, fields: Set[str]) -> int | None:
        """The number of the last step that changed one of these fields of a card or link, or None if none did."""
        for number in range(len(self._edits), 0, -1):
            if any(edit.target == target and edit.field in fields for edit in self._edits[number - 1]):
                return number
        return None

    def check(self, action: StepAction, author: Author, records: Mapping[str, SharedDecision]) -> None:
        """Raise `StepRefused` if this author may not do this now.

        `records` are the decision records that exist, by ID. Nobody may name another one. The agent can't
        settle or replace a decision, rewrite the card of a final record, move a card, or change what a person
        has edited. The hub turns a `locked` refusal into a suggestion.
        """
        named = None
        if isinstance(action, AddCard):
            named = action.record
        elif isinstance(action, ChangeCard):
            named = action.changes.record
        if named is not None and named not in records:
            raise StepRefused("not_found", f"there's no decision record {named}")
        if author.kind == "person":
            return

        match action:
            case AddCard(kind="decision"):
                if named is None or records[named].status != "final":
                    raise StepRefused("not_allowed", "only a person can settle a decision")
            case LinkCards(kind="replaces"):
                raise StepRefused("not_allowed", "only a person can replace a decision")
            case ChangeCard():
                self._check_agents_change(action, records)
            case Withdraw():
                self._refuse_if_locked(action.target)
            case Undo():
                edits = self._edits_of(action.step)
                if self._steps[action.step - 1].author.kind == "person":
                    raise StepRefused("locked", f"a person made step {action.step}")
                for edit in edits:
                    self._refuse_if_locked(edit.target)
                    self._refuse_if_rewritten(edit.target, {edit.field}, records)

    def _check_agents_change(self, action: ChangeCard, records: Mapping[str, SharedDecision]) -> None:
        card, changes = self._card(action.card), action.changes
        fields = changes.model_fields_set
        if "place" in fields:
            raise StepRefused("not_allowed", "only a person can move a card")
        if ("kind" in fields and changes.kind == "decision") or (
            "status" in fields and changes.status in ("final", "replaced")
        ):
            raise StepRefused("not_allowed", "only a person can settle or replace a decision")
        if fields == {"record"} and card.record is None:
            return
        self._refuse_if_locked(card.id)
        self._refuse_if_rewritten(card.id, fields, records)

    def apply(self, step: Step) -> Touched:
        """Play one step. Raise `StepRefused`, and change nothing, if it doesn't fit the board."""
        if step.number != self.next_number:
            raise StepRefused("not_valid", f"step {step.number} came when {self.next_number} was next")
        cards, links = dict(self._cards), dict(self._links)
        try:
            edits = self._play(step)
        except ValidationError as error:
            self._cards, self._links = cards, links
            raise StepRefused("not_valid", error.errors()[0]["msg"].removeprefix("Value error, ")) from error
        except StepRefused:
            self._cards, self._links = cards, links
            raise
        self._steps.append(step)
        self._edits.append(edits)
        return Touched(
            cards=tuple(card for name, card in self._cards.items() if _differs(card, cards.get(name))),
            links=tuple(link for name, link in self._links.items() if _differs(link, links.get(name))),
        )

    def _play(self, step: Step) -> tuple[_Edit, ...]:
        action = step.action
        match action:
            case AddCard():
                if action.card in self._cards:
                    raise StepRefused("already_there", f"there's already a card {action.card}")
                self._cards[action.card] = Card(
                    id=action.card,
                    kind=action.kind,
                    text=action.text,
                    status=_first_status(action.kind),
                    parent=action.parent,
                    owner=action.owner,
                    due=action.due,
                    place=action.place,
                    record=action.record,
                    author=step.author,
                    added_at=step.at,
                    lines=step.lines,
                    locked=step.author.kind == "person",
                    withdrawn=None,
                )
                self._refuse_bad_parent(action.card)
                return (_Edit(action.card, "withdrawn", before=UNDONE, after=None),)

            case LinkCards():
                if action.link in self._links:
                    raise StepRefused("already_there", f"there's already a link {action.link}")
                self._card(action.source)
                self._card(action.target)
                self._links[action.link] = CardLink(
                    id=action.link,
                    kind=action.kind,
                    source=action.source,
                    target=action.target,
                    author=step.author,
                    withdrawn=None,
                )
                return (_Edit(action.link, "withdrawn", before=UNDONE, after=None),)

            case ChangeCard():
                card = self._card(action.card)
                new = {name: getattr(action.changes, name) for name in action.changes.model_fields_set}
                if new.get("kind", card.kind) != card.kind:
                    new.setdefault("status", _first_status(new["kind"]))
                edits = tuple(_Edit(card.id, name, getattr(card, name), new[name]) for name in sorted(new))
                self._write(edits, step)
                self._refuse_bad_parent(card.id)
                return edits

            case Withdraw():
                target = self._find(action.target)
                if target.withdrawn is not None:
                    raise StepRefused("changed_since", f"{action.target} is already withdrawn")
                edits = (_Edit(target.id, "withdrawn", None, action.why),)
                self._write(edits, step)
                return edits

            case Undo():
                edits = tuple(
                    _Edit(edit.target, edit.field, before=edit.after, after=edit.before)
                    for edit in self._edits_of(action.step)
                )
                for edit in edits:
                    if getattr(self._find(edit.target), edit.field) != edit.before:
                        raise StepRefused("changed_since", f"{edit.target} has changed since step {action.step}")
                self._write(edits, step)
                for edit in edits:
                    if edit.field == "parent":
                        self._refuse_bad_parent(edit.target)
                return edits

    def _write(self, edits: tuple[_Edit, ...], step: Step) -> None:
        """Change one card or link, and note on a card who touched it and which talk it came from."""
        target = self._find(edits[0].target)
        values = {**target.model_dump(), **{edit.field: edit.after for edit in edits}}
        if isinstance(target, CardLink):
            self._links[target.id] = CardLink.model_validate(values)
            return
        values["lines"] = tuple(dict.fromkeys((*target.lines, *step.lines)))
        moved_only = all(edit.field == "place" for edit in edits)
        values["locked"] = target.locked or (step.author.kind == "person" and not moved_only)
        self._cards[target.id] = Card.model_validate(values)

    def _card(self, name: str) -> Card:
        if name not in self._cards:
            raise StepRefused("not_found", f"there's no card {name}")
        return self._cards[name]

    def _find(self, name: str) -> Card | CardLink:
        if name in self._links:
            return self._links[name]
        return self._card(name)

    def _edits_of(self, number: int) -> tuple[_Edit, ...]:
        if number > len(self._edits):
            raise StepRefused("not_found", f"there's no step {number}")
        return self._edits[number - 1]

    def _refuse_if_locked(self, name: str) -> None:
        target = self._find(name)
        if target.locked if isinstance(target, Card) else target.author.kind == "person":
            raise StepRefused("locked", f"a person has edited {name}")

    def _refuse_if_rewritten(self, name: str, fields: Set[str], records: Mapping[str, SharedDecision]) -> None:
        """A decision card that stands for a final record says what the team settled, and goes on saying it."""
        card = self._cards.get(name)
        if card is None or card.kind != "decision" or card.record is None or not fields & {"kind", "text", "record"}:
            return
        if (record := records.get(card.record)) and record.status == "final":
            raise StepRefused("not_allowed", f"only a person can rewrite {name}, which stands for a final decision")

    def _refuse_bad_parent(self, name: str) -> None:
        seen = {name}
        parent = self._cards[name].parent
        while parent is not None:
            if parent in seen:
                raise StepRefused("not_valid", f"{name} would end up under itself")
            seen.add(parent)
            parent = self._card(parent).parent


def _differs(new: Card | CardLink, old: Card | CardLink | None) -> bool:
    return new is not old and new != old  # comparing every field of every card is slow on a big board


def _first_status(kind: str) -> Any:
    return next(iter(STATUSES[kind]), None)


def replay(steps: Iterable[Step]) -> Board:
    """The board that these steps make, starting from an empty one."""
    return Replay(steps).board
