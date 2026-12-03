"""The meeting in `meeting.json`, with its right answers. `README.md` says what's in it."""

from datetime import datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from buildberry.brand import brand
from buildberry.contracts.decision import DecisionRecord, PrivateDecision, RejectedOption, SharedDecision
from buildberry.contracts.events import FinalChoice

HERE = Path(__file__).parent
SOUND = HERE / "meeting.ogg"
TIMES = HERE / "meeting.times.json"


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SpokenLine(_Part):
    id: str
    who: str
    text: str
    when: Literal["after", "answered", "hand", "speaking", "silent"]
    """What it waits for: the line before it, the end of the agent's answer, its hand, its voice, or its silence."""
    wait: int
    """Milliseconds it comes after that."""


class RightCard(_Part):
    name: str
    kind: Literal["decision", "idea", "question", "job"]
    text: str
    words: tuple[str, ...]
    """A card is this one if it has one of these words in it, or any with the same meaning to a person."""
    because: tuple[str, ...]
    rejected: tuple[str, ...]
    only_while: tuple[str, ...]
    owner: str | None
    due: str | None
    lines: tuple[str, ...]


class RightCall(_Part):
    line: str
    kind: Literal["question", "order"]
    record: str | None
    """The record the answer rests on: the ID of an earlier one, or the name of a card."""
    says: tuple[str, ...]
    """One of these words is in a right answer."""
    right: str


class RightHand(_Part):
    lines: tuple[str, ...]
    record: str
    called_on: str
    says: tuple[str, ...]
    right: str


class Silent(_Part):
    line: str
    why: str


class NotADecision(_Part):
    words: tuple[str, ...]
    why: str


class Answers(_Part):
    cards: tuple[RightCard, ...]
    calls: tuple[RightCall, ...]
    hand: RightHand
    silent: tuple[Silent, ...]
    not_a_decision: tuple[NotADecision, ...]


class Rejected(_Part):
    option: str
    why: str


class Earlier(_Part):
    """What was decided in the meeting before this one."""

    id: str
    title: str
    choice: str
    why: str
    rejected: tuple[Rejected, ...]


class WholeMeeting(_Part):
    title: str
    people: tuple[str, ...]
    words: tuple[str, ...]
    voices: dict[str, str]
    earlier: tuple[Earlier, ...]
    lines: tuple[SpokenLine, ...]
    answers: Answers


@cache
def the_meeting() -> WholeMeeting:
    """It, with the agent's name filled in."""
    text = (HERE / "meeting.json").read_text(encoding="utf-8")
    return WholeMeeting.model_validate_json(text.replace("{agent}", brand().agent.name))


def earlier_records(meeting: WholeMeeting, today: datetime) -> list[DecisionRecord]:
    """What was decided three weeks before."""
    return [
        DecisionRecord(
            shared=SharedDecision(
                id=one.id,
                title=one.title,
                choice=one.choice,
                why=one.why,
                rejected=tuple(RejectedOption(option=other.option, why=other.why) for other in one.rejected),
                status="final",
                decided_at=today - timedelta(days=21),
                meeting_id="meeting-earlier",
            ),
            private=PrivateDecision(moment=None),
        )
        for one in meeting.earlier
    ]


def right_answer(text: str, meeting: WholeMeeting) -> tuple[FinalChoice, RightCard | None]:
    """What a person taps when the board asks this, and which card of the right answers it's about."""
    said = text.lower()
    if not all(word in said for word in ("phone", "number")):
        for card in meeting.answers.cards:
            if card.kind in ("decision", "idea") and any(word in said for word in card.words):
                return ("final" if card.kind == "decision" else "idea"), card
    return "not_a_decision", None
