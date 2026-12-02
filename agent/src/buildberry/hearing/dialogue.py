"""The test dialogue: a short made-up meeting between two people, as text, as sound, and with its right answers.

It's in `contracts/samples/dialogue/`, and its README says what's in each file. There are two versions. In `corrected`
the team notices by itself that it's about to break an earlier decision. In `not_corrected` nobody does.

`buildberry make-dialogue` makes the sound and notes when each line is said.
"""

from pathlib import Path
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict

from ..brand import brand
from ..contracts.base import LineId, SpeakerId
from ..contracts.events import Line
from ..contracts.steps import CardKind
from ..places import CONTRACTS

FOLDER = CONTRACTS / "samples" / "dialogue"

type Version = Literal["corrected", "not_corrected"]
VERSIONS: tuple[Version, ...] = get_args(Version.__value__)


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _MaybeInOne(_Part):
    only_in: Version | None
    """The version it belongs to, or None for both."""


class SpokenLine(_MaybeInOne):
    id: LineId
    speaker: SpeakerId
    text: str


class ExpectedCard(_MaybeInOne):
    """Something that should end up on the board, in these words or others."""

    name: str
    kind: CardKind
    """`decision` is what should be final once a person has said so."""
    text: str
    because: tuple[str, ...]
    rejected: tuple[str, ...]
    only_while: tuple[str, ...]
    owner: str | None
    due: str | None
    """As it was said."""
    lines: tuple[LineId, ...]


class ExpectedCall(_MaybeInOne):
    """A line that speaks to the agent. No other line does."""

    line: LineId
    kind: Literal["question", "order"]
    about: str
    """The name of a card."""


class ExpectedHand(_MaybeInOne):
    """Talk that goes against a decision, and whether the agent's hand should go up for it."""

    lines: tuple[LineId, ...]
    card: str
    hand: Literal["up", "down"]
    why: str


class Answers(_Part):
    cards: tuple[ExpectedCard, ...]
    calls: tuple[ExpectedCall, ...]
    against_a_decision: tuple[ExpectedHand, ...]


class Dialogue(_Part):
    """One version of it, with the agent's name filled in."""

    title: str
    people: tuple[str, ...]
    words: tuple[str, ...]
    lines: tuple[SpokenLine, ...]
    answers: Answers


class Spoken(_Part):
    """When each line is said in the made sound."""

    agent: str
    """The name the voices call the agent by."""
    voices: str
    """What spoke it."""
    times: dict[LineId, tuple[int, int]]
    """Where each line starts and ends, in milliseconds."""


def dialogue(version: Version) -> Dialogue:
    text = (FOLDER / "dialogue.json").read_text(encoding="utf-8")
    both = Dialogue.model_validate_json(text.replace("{agent}", brand().agent.name))

    def mine[Item: _MaybeInOne](items: tuple[Item, ...]) -> tuple[Item, ...]:
        return tuple(item for item in items if item.only_in in (None, version))

    answers = Answers(
        cards=mine(both.answers.cards),
        calls=mine(both.answers.calls),
        against_a_decision=mine(both.answers.against_a_decision),
    )
    return both.model_copy(update={"lines": mine(both.lines), "answers": answers})


def sound_of(version: Version) -> Path:
    return FOLDER / f"{version}.ogg"


def spoken(version: Version) -> Spoken:
    return Spoken.model_validate_json((FOLDER / f"{version}.times.json").read_bytes())


def lines_of(version: Version) -> list[Line]:
    """The live text of the made sound, as a perfect speech service would give it."""
    times = spoken(version).times
    return [
        Line(
            id=line.id,
            speaker=line.speaker,
            text=line.text,
            start=times[line.id][0],
            end=times[line.id][1],
            settled=True,
        )
        for line in dialogue(version).lines
    ]


def version_of(path: Path) -> Version | None:
    """Which version this sound file is, or None if it's another recording."""
    return next((version for version in VERSIONS if path.resolve() == sound_of(version)), None)
