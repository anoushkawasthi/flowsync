"""Small made-up meetings, with only what a test is about."""

from datetime import datetime, timedelta

from buildberry.contracts.events import Answer, FinalQuestion, Hand, Line, Meeting
from buildberry.contracts.steps import Author, Step, StepAction
from buildberry.hand.saved import Outcome, SavedHand
from buildberry.scores.held import AgentsCard, Held, Kind, agents_cards
from buildberry.scores.sheet import Form, empty_form
from buildberry.voice.timings import Timing

BEGAN_AT = datetime.fromisoformat("2026-12-04T15:00:00+05:30")
AGENT = Author(kind="agent")
PERSON = Author(kind="person")


def held(*said: str, cards: tuple[AgentsCard, ...] = (), **more: object) -> Held:
    """Each line takes four seconds, and the next one begins a second later."""
    lines = [
        Line(id=f"line-{number}", speaker="speaker-1", text=text, start=number * 5000, end=number * 5000 + 4000,
             settled=True)
        for number, text in enumerate(said, start=1)
    ]  # fmt: skip
    meeting = Meeting(
        id="meeting-small", title="Small", mode="table", people=("Asha",), words=(), began_at=BEGAN_AT, length=3_600_000
    )
    return Held(meeting, lines, {"speaker-1": "Asha"}, list(cards), **more)  # type: ignore[arg-type]


def form(of: Held, **filled: object) -> Form:
    made = empty_form(of)
    made.calls = []
    for name, value in filled.items():
        setattr(made, name, value)
    return made


def card(kind: Kind, *lines: int, name: str = "", only_asked: bool = False, option: bool = False) -> AgentsCard:
    name = name or f"card-{kind}-{'-'.join(map(str, lines))}"
    return AgentsCard(name, kind, name, tuple(f"line-{one}" for one in lines), option=option, only_asked=only_asked)


def hand(up: int, *lines: int, down: int | None = None, outcome: Outcome | None = None) -> SavedHand:
    raised = Hand(
        id=f"hand-{up}",
        reason="against_a_decision",
        record="decision-one",
        card=None,
        sentence="Woh humne mana kiya tha.",
        lines=tuple(f"line-{one}" for one in lines),
    )
    return SavedHand(hand=raised, up=up, down=down, outcome=outcome)


def answer(number: int, question: str | None, hand: str | None = None, text: str = "Haan.") -> Answer:
    return Answer(
        id=f"answer-{number}", question=question, hand=hand, text=text, records=(), clip=None, voice="off", said=""
    )


def timing(number: int, over: int, wait: int | None, typed: bool = False) -> Timing:
    """`over` is when the question was over in the meeting's time."""
    return Timing(
        at=BEGAN_AT + timedelta(milliseconds=over),
        answer=f"answer-{number}",
        typed=typed,
        understood=100,
        first_words=200,
        first_sound=wait,
        answer_sound=wait,
    )


def board(
    *steps: tuple[Author, tuple[int, ...], StepAction], asked: tuple[FinalQuestion, ...] = ()
) -> list[AgentsCard]:
    """The agent's cards after these steps."""
    made = [
        Step(number=number, at=number * 1000, author=author, lines=tuple(f"line-{one}" for one in lines), action=action)
        for number, (author, lines, action) in enumerate(steps, start=1)
    ]
    return agents_cards(made, list(asked))
