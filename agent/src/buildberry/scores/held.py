"""What the program saved of a meeting, as far as it's the agent's own doing.

People also work on the board by hand, during the meeting and after it. A card they added or struck through there says
nothing about what the agent understood, so those steps are left out. A step that somebody ordered aloud counts, and so
does the answer to "Final?": the agent had to understand or ask for that.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from ..contracts.events import Answer, FinalQuestion, Line, Meeting
from ..contracts.replay import Replay
from ..contracts.steps import Card, Step
from ..hand.saved import SavedHand, saved_hands
from ..hub.state import State
from ..hub.store import Store
from ..places import data_folder
from ..voice import timings
from ..voice.timings import Timing

type Kind = Literal["final", "idea", "open", "job"]


class NotThere(Exception):
    """A meeting that can't be found. The message says what to do."""


@dataclass(frozen=True)
class AgentsCard:
    """A card as the agent left it."""

    card: str
    kind: Kind
    text: str
    lines: tuple[str, ...]
    option: bool = False
    """It's one possible answer to a question, and not an idea of its own."""
    only_asked: bool = False
    """The agent asked whether it's final, and nobody answered."""


@dataclass(frozen=True)
class Held:
    meeting: Meeting
    lines: list[Line]
    """Every line that has words, in the order they were said."""
    people: dict[str, str]
    """The names of the voices that have one."""
    cards: list[AgentsCard]
    hands: list[SavedHand] = field(default_factory=list)
    answers: list[Answer] = field(default_factory=list)
    """In the order they were given."""
    times: dict[str, Timing] = field(default_factory=dict)
    """How long people waited for an answer, by its ID. Only those that were spoken have one."""

    def who(self, line: Line) -> str:
        return self.people.get(line.speaker or "") or (line.speaker or "somebody").replace("speaker-", "voice ")

    @property
    def length(self) -> int:
        return self.meeting.length or max((line.end for line in self.lines), default=0)


def held_from(state: State, hands: list[SavedHand], times: dict[str, Timing]) -> Held:
    assert state.meeting is not None
    said = (line for line in state.lines.values() if line.settled and line.text.strip())
    return Held(
        meeting=state.meeting,
        lines=sorted(said, key=lambda line: line.start),
        people={speaker.id: speaker.name for speaker in state.speakers.values() if speaker.name},
        cards=agents_cards(state.steps, list(state.questions.values())),
        hands=hands,
        answers=list(state.answers.values()),
        times=times,
    )


def open_store() -> Store:
    """What the live program saved. Nothing is made if it hasn't saved anything yet."""
    file = data_folder() / "hub" / "hub.sqlite3"
    if not file.exists():
        raise NotThere(
            f"No meeting has been saved in {data_folder()}. If the program keeps its data in another folder, name it "
            "in BUILDBERRY_DATA."
        )
    return Store(file.parent)


def find(store: Store, words: str) -> Meeting:
    """The meeting with this ID, or the only one with this in its ID or title."""
    meetings = store.meetings()
    fits = [one for one in meetings if one.id == words] or [
        one for one in meetings if words.lower() in one.id.lower() or words.lower() in one.title.lower()
    ]
    if len(fits) == 1:
        return fits[0]
    some = "\n".join(f"  {one.id}  {one.title}" for one in fits or meetings)
    raise NotThere(
        f"{len(fits)} meetings fit “{words}”:\n{some}"
        if fits
        else f"There's no meeting “{words}”. There are:\n{some or '  none'}"
    )


def read_held(store: Store, meeting: str, hands: Path | None = None) -> Held:
    """A meeting from what was saved while it was held."""
    state = store.load(meeting)
    if state is None:
        raise NotThere(f"There's no meeting {meeting} in the program's data any more.")
    times = {one.answer: one for one in timings.read() if one.answer in state.answers}
    return held_from(state, list(saved_hands(hands or data_folder("hands"), meeting).values()), times)


DOINGS = ("kind", "status", "withdrawn")
"""What of a card tells how the agent understood it."""


def by_hand(step: Step) -> bool:
    """Whether a person made this step on the board itself. Everything else comes from something that was said."""
    return step.author.kind == "person" and not step.lines


def agents_cards(steps: list[Step], asked: list[FinalQuestion]) -> list[AgentsCard]:
    """The cards that count for or against the agent, in the order they were added."""
    replay = Replay()
    kept: dict[str, Card] = {}
    now: dict[str, Card] = {}
    for step in steps:
        replay.apply(step)
        before, now = now, {card.id: card for card in replay.board.cards}
        if by_hand(step):
            continue
        for name, card in now.items():
            old = before.get(name)
            if old is None:
                # The agent can't settle anything itself: it only brings back what an earlier meeting decided.
                if not (card.kind == "decision" and step.author.kind == "agent"):
                    kept[name] = card
            elif name in kept:
                changed = {what: getattr(card, what) for what in DOINGS if getattr(card, what) != getattr(old, what)}
                kept[name] = kept[name].model_copy(update=changed)
    cards = []
    for name, card in kept.items():
        if card.withdrawn is not None:
            continue
        # People may have put its words right by hand, and talk about it later may have added lines.
        text, lines, kind = now[name].text, now[name].lines, _kind(card)
        if kind:
            cards.append(AgentsCard(name, kind, text, lines, option=card.kind == "option"))
        for question in asked:
            if question.card == name and kind != "final":
                both = tuple(dict.fromkeys((*lines, *question.lines)))
                cards.append(AgentsCard(name, "final", question.text, both, only_asked=True))
    return cards


def _kind(card: Card) -> Kind | None:
    match card.kind:
        case "decision":
            return "final"
        case "idea" | "option":
            return "idea"
        case "question":
            return "open" if card.status == "open" else None
        case "job":
            return "job"
        case _:
            return None
