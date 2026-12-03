"""From new lines of talk to steps on the board and "final, or just an idea?" questions.

Claude gets the board, the lines before and the new lines, and says what changes. Everything it points to is looked up
here. What isn't there is left out and counted, and so is whatever would rest on it. Each card becomes its own proposal,
so it points to exactly the lines it came from, and one that the hub refuses takes no other with it.
"""

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal

from pydantic import BaseModel

from ..brand import brand
from ..claude import Checker, Claude, prompt
from ..contracts.decision import SharedDecision
from ..contracts.events import FinalQuestion, Line
from ..contracts.inside import StepsProposed
from ..contracts.steps import AddCard, Author, Card, CardChanges, ChangeCard, LinkCards, StepAction, Withdraw
from ..hub.state import State
from .words import as_json, line_for_claude, name_for, people_in, says, settled_already

log = logging.getLogger(__name__)

JOB = "notes"
VERSION = 3
AGENT = Author(kind="agent")
DAYS_AHEAD = 14

FINAL_WORDS = ("final", "pakka", "done", "agreed", "confirmed")
"""Words that often settle what was suggested just before. Claude is told which lines have one, and judges by itself."""

_SOMEBODYS = re.compile(
    r"\b(?:who|whom|whose|kaun|kon|kaunsa|kis|kisko|kise|kisne|main|mai|i|i'll|i'm|you|tum|tu|aap)\b", re.IGNORECASE
)
"""Somebody asks whose work it is, takes it or gives it to the one they speak to. The notes may not know their names."""

_SOMEBODY = r"speaker(?:[- ]?\d+)?|somebody|someone|one person|a person"
_TALKS = r"recall|remember|mention|say|said|ask|wonder|discuss|talk|explain|repeat|point(?:s|ed)? out"
_WANTS = r"want|think|thought|believe|suggest|propose|feel|felt|agree|disagree|call|prefer|like"

type NewKind = Literal["question", "option", "idea", "job", "reason"]


# What Claude sends back


class _Heard(BaseModel):
    line: str
    words: str
    says: str
    gives: Literal["question", "option", "idea", "job", "reason", "change", "nothing"]
    card: str | None
    settles: str | None


class _New(BaseModel):
    name: str
    kind: NewKind
    text: str
    about: str | None
    stance: Literal["supports", "rejects"] | None
    owner: str | None
    due: str | None
    lines: list[str]


class _Change(BaseModel):
    card: str
    kind: Literal["question", "option", "idea", "job"] | None
    text: str | None
    owner: str | None
    due: str | None
    done: bool | None
    lines: list[str]


class _Withdraw(BaseModel):
    card: str
    why: str
    lines: list[str]


class _Decided(BaseModel):
    card: str
    settles: str
    lines: list[str]


class Reply(BaseModel):
    heard: list[_Heard]
    """Claude's working note. It takes the place of thinking, which would take several seconds longer."""
    new: list[_New]
    changes: list[_Change]
    withdraw: list[_Withdraw]
    decided: list[_Decided]


@dataclass(frozen=True)
class Batch:
    """What the talk changes. The steps come first, because a question may be about a card that they add."""

    steps: tuple[StepsProposed, ...] = ()
    questions: tuple[FinalQuestion, ...] = ()


async def read_talk(
    claude: Claude,
    state: State,
    before: Sequence[Line],
    new: Sequence[Line],
    decided_before: Sequence[str] = (),
    records: Sequence[SharedDecision] = (),
) -> Batch:
    """Ask what the new lines change. `decided_before` are the final decisions of earlier meetings, as sentences.

    What one of the `records` settled isn't asked about again.
    """

    def check(reply: Reply, checker: Checker) -> Batch:
        return _Reader(state, before, new, checker, records).read(reply)

    data = as_json(
        {
            "board": _board(state),
            "before": [_line(line, state) for line in before],
            "new": [_line(line, state) for line in new],
        }
    )
    stable = _meeting(state, decided_before)
    return (await claude.ask(JOB, prompt("notes", VERSION), data, stable=stable, reply=Reply, check=check)).value


def to_agent(line: Line) -> bool:
    """Whether the line has the agent's name in it."""
    return says(brand().agent.name, line.text)


def _meeting(state: State, decided_before: Sequence[str]) -> str:
    meeting = state.meeting
    assert meeting is not None
    today = meeting.began_at.date()
    days = [today + timedelta(days=ahead) for ahead in range(DAYS_AHEAD)]
    return as_json(
        {
            "meeting": meeting.title,
            "agent": brand().agent.name,
            "people": meeting.people,
            "words": meeting.words,
            "today": f"{today:%A} {today}",
            "days": [f"{day:%A} {day}" for day in days],
            "decided_before": list(decided_before),
        }
    )


def _line(line: Line, state: State) -> dict[str, Any]:
    seen = line_for_claude(line, state)
    if to_agent(line):
        return seen | {"to_agent": True}
    return seen | ({"says_final": True} if any(says(word, line.text) for word in FINAL_WORDS) else {})


def _board(state: State) -> list[dict[str, Any]]:
    """The cards, without the fields that are empty."""
    board = state.replay.board
    asked = {question.card for question in state.questions.values()}
    links: dict[str, dict[str, str]] = {}
    for link in board.links:
        if link.withdrawn is None and link.kind in ("supports", "rejects"):
            links.setdefault(link.source, {})[link.kind] = link.target
    cards = []
    for card in board.cards:
        seen: dict[str, Any] = {"id": card.id, "kind": card.kind, "text": card.text}
        if card.withdrawn is not None:
            cards.append(seen | {"withdrawn": card.withdrawn})
            continue
        seen |= {
            "status": card.status,
            "under": card.parent,
            "owner": card.owner,
            "due": card.due and card.due.isoformat(),
            "asked": card.id in asked,
            **links.get(card.id, {}),
        }
        cards.append({name: value for name, value in seen.items() if value})
    return cards


class _Reader:
    """Turns one reply into a batch."""

    def __init__(
        self,
        state: State,
        before: Sequence[Line],
        new: Sequence[Line],
        checker: Checker,
        records: Sequence[SharedDecision],
    ) -> None:
        self._state = state
        self._records = records
        self._checker = checker
        self._lines = {line.id: line for line in (*before, *new)}
        self._new = {line.id for line in new}
        self._cards = {card.id: card for card in state.replay.board.cards}
        self._kinds: dict[str, str] = {name: card.kind for name, card in self._cards.items()}
        self._names: dict[str, str] = {}
        """The real IDs of this reply's new cards, by the names that Claude gave them."""
        self._steps: list[StepsProposed] = []
        self._settled: set[str] = set()
        """The cards that were settled, as Claude names them."""
        self._again: set[str] = set()
        """Those of them that say what's final already."""
        self._needed: set[str] = set()
        """What new cards from the new lines are about. An old line may only now turn out to be a question."""
        self._closed: str | None = None
        """The question that this reply says is answered, if it's only one."""

    def read(self, reply: Reply) -> Batch:
        self._settled = {decided.card for decided in reply.decided}
        self._again = self._settled_again(reply)
        self._needed = {new.about for new in reply.new if new.about and self._new.intersection(new.lines)}
        answered = {change.card for change in reply.changes if change.done and self._is_open_question(change.card)}
        self._closed = answered.pop() if len(answered) == 1 else None
        order: tuple[NewKind, ...] = ("question", "option", "idea", "job", "reason")
        for new in sorted(reply.new, key=lambda new: order.index(new.kind)):  # what others hang on comes first
            self._add(new)
        for decided in reply.decided:
            self._make_choice(decided, reply.changes)
        for change in reply.changes:
            self._change(change)
        for withdraw in reply.withdraw:
            if withdraw.card in self._settled:
                continue
            if (card := self._live(withdraw.card)) and card.kind != "decision":
                why = withdraw.why.strip() or "No longer wanted"
                self._propose(withdraw.lines, Withdraw(target=card.id, why=why))
        withdrawn = {action.target for step in self._steps for action in step.actions if isinstance(action, Withdraw)}
        questions: dict[str, FinalQuestion] = {}
        for decided in reply.decided:
            question = self._ask(decided)
            if question and question.card not in withdrawn:
                questions.setdefault(question.card, question)
        return Batch(tuple(self._steps), tuple(questions.values()))

    def _settled_again(self, reply: Reply) -> set[str]:
        texts = {name: card.text for name, card in self._cards.items()} | {new.name: new.text for new in reply.new}
        return {
            decided.card
            for decided in reply.decided
            if any(
                settled_already(text, self._state, self._records)
                for text in (decided.settles, texts.get(decided.card, ""))
            )
        }

    def _add(self, new: _New) -> None:
        text = new.text.strip()
        if not text:
            return
        if new.name in self._again:
            log.info("left out a card for what's final already: %s", text)
            return
        if self._tells_who_talks(text):
            log.info("left out a card that only tells what somebody says: %s", text)
            return
        old = self._lines.keys() - self._new
        if new.name not in self._needed and old.intersection(new.lines) and not self._new.intersection(new.lines):
            log.info("left out a card that only rests on lines that were read before: %s", text)
            return
        owner = self._person(new.owner) if new.kind != "reason" else None
        kind = new.kind
        if kind == "job" and (self._is_a_choice(new.name, owner) or self._is_nobodys(new, owner)):
            kind = "idea"
        card = name_for("card", text, self._kinds)
        about = self._id(new.about) if new.about else None
        actions: list[StepAction] = [
            AddCard(
                card=card,
                kind=kind,
                text=text,
                parent=about if kind == "option" and self._kinds.get(about or "") == "question" else None,
                owner=owner,
                due=self._day(new.due) if kind == "job" else None,
            )
        ]
        if new.kind == "reason":
            if about is None or new.stance is None:
                log.info("left out a reason that's about nothing: %s", text)
                return
            link = f"link-{card.removeprefix('card-')}"
            actions.append(LinkCards(link=link, kind=new.stance, source=card, target=about))
        if self._propose(new.lines, *actions):
            self._names[new.name] = card
            self._kinds[card] = kind

    def _is_open_question(self, name: str) -> bool:
        card = self._cards.get(name)
        return card is not None and card.kind == "question" and card.status == "open" and card.withdrawn is None

    def _is_a_choice(self, name: str, owner: str | None) -> bool:
        """Whether something is what the team settled on, and not work that somebody has: nobody was named for it."""
        return name in self._settled and owner is None

    def _is_nobodys(self, new: _New, owner: str | None) -> bool:
        """Whether it's an order that names nobody, and nobody asked who does it: "Index add kar do."."""
        said = [self._lines[line].text for line in new.lines if line in self._lines]
        return owner is None and self._day(new.due) is None and not any(map(_SOMEBODYS.search, said))

    def _tells_who_talks(self, text: str) -> bool:
        """Whether it's about the talk and not about the project: "Speaker recalls that Redis was final"."""
        people = "|".join(map(re.escape, sorted(people_in(self._state))))
        everybody = f"the team|team|they|{people}" if people else "the team|team|they"
        about_the_talk = (
            rf"(?:the )?(?:(?:{_SOMEBODY}) (?:now |also |still )?(?:{_TALKS}|{_WANTS})"
            rf"|(?:{everybody}) (?:now |also |still )?(?:{_TALKS}))(?:s|es|ed|d)?\b"
        )
        return re.match(about_the_talk, text, re.IGNORECASE) is not None

    def _is_asked(self, card: str) -> bool:
        return any(question.card == card for question in self._state.questions.values())

    def _make_choice(self, decided: _Decided, changes: Sequence[_Change]) -> None:
        """Turn a job on the board into an idea if the team settled on it and nobody has it, so people can be asked."""
        card = self._cards.get(decided.card)
        if card is None or card.kind != "job" or card.withdrawn is not None or card.due is not None:
            return
        named = [self._person(change.owner) for change in changes if change.card == card.id]
        if not self._is_a_choice(card.id, next(filter(None, named), card.owner)):
            return
        if self._propose(decided.lines, ChangeCard(card=card.id, changes=CardChanges(kind="idea"))):
            self._cards[card.id] = card.model_copy(update={"kind": "idea", "status": None})
            self._kinds[card.id] = "idea"

    def _change(self, change: _Change) -> None:
        card = self._live(change.card)
        if card is None:
            return
        values: dict[str, Any] = {}
        owner = self._person(change.owner)
        if card.kind != "decision":
            choice = change.kind == "job" and self._is_a_choice(card.id, owner or card.owner)
            if change.kind and card.kind != "reason" and not choice:
                values["kind"] = change.kind
                if change.kind != "option":
                    values["parent"] = None
            elif owner and card.kind == "idea" and card.id not in self._settled and not self._is_asked(card.id):
                values["kind"] = "job"  # somebody has it now
            if change.text and change.text.strip() and not self._tells_who_talks(change.text.strip()):
                values["text"] = change.text.strip()
        kind = values.get("kind", card.kind)
        if owner:
            values["owner"] = owner
        if kind == "job" and (due := self._day(change.due)):
            values["due"] = due
        if kind in ("question", "job") and change.done is not None:
            values["status"] = "done" if change.done else "open"
        values = {name: value for name, value in values.items() if value != getattr(card, name)}
        if values:
            self._propose(change.lines, ChangeCard(card=card.id, changes=CardChanges(**values)))

    def _ask(self, decided: _Decided) -> FinalQuestion | None:
        if decided.card in self._again:
            return None
        card = self._id(decided.card) or self._closed
        if card is None or not decided.settles.strip():
            return None
        if self._kinds[card] == "question":
            card = self._answer_to(card, decided)
            if card is None:
                return None
        there = self._cards.get(card)
        if self._kinds[card] not in ("idea", "option") or (there and there.withdrawn is not None):
            log.info("%s can't be settled, so nobody is asked about it", card)
            return None
        if self._is_asked(card):
            return None
        # What somebody says to the agent doesn't settle anything, and neither does what was there before.
        lines = [line for line in self._known(decided.lines) if not to_agent(self._lines[line])]
        if not self._new.intersection(lines):
            log.info("nothing new settles %s, so nobody is asked about it", card)
            return None
        asked = {question.id for question in self._state.questions.values()}
        name = name_for("question", f"{card.removeprefix('card-')} {lines[-1].removeprefix('line-')}", asked)
        return FinalQuestion(id=name, card=card, text=decided.settles.strip(), lines=tuple(lines))

    def _answer_to(self, question: str, decided: _Decided) -> str | None:
        """A card for the answer, when Claude names the question that was settled, or an answer that has no card."""
        cards = self._cards.values()
        if any(card.parent == question and card.kind == "decision" and card.withdrawn is None for card in cards):
            return None
        if not self._new.intersection(decided.lines):
            return None
        text = decided.settles.strip()
        card = name_for("card", text, self._kinds)
        if not self._propose(decided.lines, AddCard(card=card, kind="option", text=text, parent=question)):
            return None
        self._kinds[card] = "option"
        return card

    def _propose(self, lines: Sequence[str], *actions: StepAction) -> bool:
        known = self._known(lines)
        if known:
            self._steps.append(StepsProposed(author=AGENT, lines=tuple(known), actions=actions))
        return bool(known)

    def _known(self, lines: Sequence[str]) -> list[str]:
        """The ones of these lines that Claude was shown, in the order they were said."""
        known = {line for line in lines if self._checker.known(line, self._lines)}
        return [line for line in self._lines if line in known]

    def _id(self, name: str) -> str | None:
        """The real ID of a card that Claude names."""
        name = self._names.get(name, name)
        return name if self._checker.known(name, self._kinds) else None

    def _live(self, name: str) -> Card | None:
        """A card that was on the board before and still counts."""
        card = self._cards.get(name) if self._checker.known(name, self._cards) else None
        return card if card and card.withdrawn is None else None

    def _person(self, name: str | None) -> str | None:
        """A name that's known in the meeting or was said in these lines."""
        if not name or not name.strip() or says(brand().agent.name, name):
            return None
        for known in people_in(self._state):
            if known.casefold() == name.strip().casefold():
                return known
        return self._checker.quote(name, *(line.text for line in self._lines.values()))

    def _day(self, day: str | None) -> date | None:
        assert self._state.meeting is not None
        try:
            due = date.fromisoformat(day) if day else None
        except ValueError:
            log.info("%s isn't a day", day)
            return None
        return due if due and due >= self._state.meeting.began_at.date() else None
