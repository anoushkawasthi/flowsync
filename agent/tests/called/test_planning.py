"""What comes of telling the agent to put an idea into the planning doc. The doc itself is a stand-in here."""

import asyncio
from dataclasses import dataclass, field
from datetime import timedelta
from typing import TYPE_CHECKING, Any

import pytest

from buildberry.called import orders
from buildberry.called.calls import called_settings
from buildberry.called.orders import NOT_CLEAR, NOT_PLANNED
from buildberry.contracts.events import AgentChanged, Ask
from buildberry.contracts.inside import AnswerPiece
from buildberry.contracts.steps import AddCard, Author, StepAction
from buildberry.notes.dialogue import BEGAN_AT
from buildberry.tracker.planning import Idea, Planning, PlanningProblem, PlanningReason

if TYPE_CHECKING:
    from .conftest import Room

ADDRESS = "https://docs.google.com/document/d/made-up/edit"
OFFLINE = "Let people read the menu without a connection."
SAVED = "Planning doc mein daal diya."
PUT_IT_IN = "{agent}, yeh idea planning doc mein daal do."


@dataclass
class Doc(Planning):
    """The planning doc. `troubles` are what happens to the next tries, and "hangs" never answers."""

    troubles: list[PlanningReason | str | None] = field(default_factory=list)
    tried: list[Idea] = field(default_factory=list)
    ideas: dict[str, Idea] = field(default_factory=dict)
    asked: asyncio.Event = field(default_factory=asyncio.Event)
    answers: asyncio.Event = field(default_factory=asyncio.Event)

    async def add(self, idea: Idea) -> str:
        self.tried.append(idea)
        self.asked.set()
        trouble = self.troubles.pop(0) if self.troubles else None
        if trouble == "hangs":
            await asyncio.Event().wait()
        if trouble in ("setup", "script", "network"):
            raise PlanningProblem(trouble)  # type: ignore[arg-type]
        await self.answers.wait()
        self.ideas.setdefault(idea.id, idea)
        return ADDRESS


@pytest.fixture
def doc(monkeypatch: pytest.MonkeyPatch) -> Doc:
    doc = Doc()
    doc.answers.set()
    monkeypatch.setattr(orders, "planning_of", lambda bus: doc)
    return doc


def plan(room: "Room", text: str = OFFLINE, say: str = SAVED) -> dict[str, Any]:
    return room.order("plan", say, text=text)


def both(room: "Room", say: str = "Note kar liya, aur planning doc mein bhi daal diya.") -> dict[str, Any]:
    note = room.order("note", say, text="Sketch the offline menu", card_kind="job")
    return note | {"orders": [*note["orders"], *plan(room)["orders"]]}


def said(room: "Room") -> list[str]:
    return [answer.text for answer in room.answers]


async def test_it_says_that_its_there_only_when_it_is(room: "Room", doc: Doc) -> None:
    doc.answers.clear()
    steps = len(room.steps)
    room.replies(plan(room))
    room.bus.publish(room.line(PUT_IT_IN.format(agent=room.name), 10))
    await asyncio.wait_for(doc.asked.wait(), 5)
    await room.rest()
    assert (said(room), await room.published(AnswerPiece), room.shown.agent) == ([], [], "thinking")

    doc.answers.set()
    await room.settle()
    assert said(room) == [SAVED]
    (idea,) = doc.ideas.values()
    assert (idea.text, idea.who, idea.meeting) == (OFFLINE, "Asha", "meeting-login")
    assert idea.said_at == BEGAN_AT + timedelta(seconds=10)
    assert len(room.steps) == steps, "the board doesn't change by it"


@pytest.mark.parametrize("kind, tries", [("setup", 1), ("script", 1), ("network", 2)])
async def test_it_says_why_it_couldnt(
    room: "Room", doc: Doc, caplog: pytest.LogCaptureFixture, kind: PlanningReason, tries: int
) -> None:
    doc.troubles = [kind, kind]
    room.replies(plan(room))
    await room.hear(PUT_IT_IN, at=10)
    assert said(room) == [NOT_PLANNED[kind]]
    assert (len(doc.tried), doc.ideas) == (tries, {})
    assert "http" not in caplog.text + said(room)[0]


@pytest.mark.parametrize("trouble", ["network", "hangs"])
async def test_it_tries_once_more_with_the_same_id(
    room: "Room", doc: Doc, monkeypatch: pytest.MonkeyPatch, trouble: str
) -> None:
    monkeypatch.setenv("BUILDBERRY_CALLED_PLAN_SECONDS", "0.02")
    room.agent._settings = called_settings()
    doc.troubles = [trouble]
    room.replies(plan(room))
    await room.hear(PUT_IT_IN, at=10)
    first, second = doc.tried
    assert first == second
    assert (list(doc.ideas), said(room)) == ([first.id], [SAVED])


async def test_a_doc_that_never_answers_is_given_up(room: "Room", doc: Doc, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUILDBERRY_CALLED_PLAN_SECONDS", "0.02")
    room.agent._settings = called_settings()
    doc.troubles = ["hangs", "hangs"]
    room.replies(plan(room))
    await room.hear(PUT_IT_IN, at=10)
    assert (len(doc.tried), said(room)) == (2, [NOT_PLANNED["network"]])


async def test_the_same_request_twice_is_one_idea(room: "Room", doc: Doc) -> None:
    """Such as when the answer to the first never arrived, and Claude words the idea in another way."""
    line = room.line(PUT_IT_IN.format(agent=room.name), 10).line
    asked = orders.Asked("yeh idea planning doc mein daal do.", "name", (line,))
    room.replies(plan(room), plan(room, "The menu also opens offline."))
    for _ in range(2):
        order = await orders.read_order(room.server.claude(), room.agent._look, asked, 12)
        assert (await orders.carry_out(room.bus, order, asked, plan_seconds=5)).say == SAVED
    assert len(doc.tried) == 2
    assert [idea.text for idea in doc.ideas.values()] == [OFFLINE]


async def test_each_idea_has_its_own_id(room: "Room", doc: Doc) -> None:
    two = plan(room)
    two["orders"] += plan(room, "Print the menu every Monday.")["orders"]
    room.replies(two)
    await room.hear("{agent}, yeh dono ideas planning doc mein daal do.", at=10)
    room.replies(plan(room, "Add photos to the menu."))
    await room.hear("{agent}, yeh bhi planning doc mein daal do.", at=30)
    assert len(doc.ideas) == 3

    doc.troubles = [None, "setup"]
    two["say"] = "Dono daal diye."
    room.replies(two)
    await room.hear("{agent}, yeh dono ideas planning doc mein daal do.", at=50)
    assert said(room)[-1] == "Planning doc mein kuch hi ideas gaye, sab nahi."


async def test_what_is_typed_twice_may_be_two_ideas(room: "Room", doc: Doc) -> None:
    for text in (OFFLINE, "Print the menu every Monday."):
        room.replies(plan(room, text))
        await room.publish(Ask(request="typed", text="Put this in the planning doc."))
    assert [idea.text for idea in doc.ideas.values()] == [OFFLINE, "Print the menu every Monday."]


async def test_together_with_the_board(room: "Room", doc: Doc) -> None:
    room.replies(both(room))
    await room.hear("{agent}, isko job bana do aur idea planning doc mein bhi daal do.", at=10)
    assert "card-sketch-the-offline-menu" in room.cards
    assert len(doc.ideas) == 1
    assert said(room) == ["Note kar liya, aur planning doc mein bhi daal diya."]


async def test_only_the_board_worked(room: "Room", doc: Doc) -> None:
    doc.troubles = ["setup"]
    room.replies(both(room))
    await room.hear("{agent}, isko job bana do aur idea planning doc mein bhi daal do.", at=10)
    assert "card-sketch-the-offline-menu" in room.cards
    assert said(room) == ["Board pe ho gaya, par planning doc mein nahi gaya, woh abhi set up nahi hai."]


@pytest.mark.parametrize(
    "trouble, says",
    [
        (None, "Planning doc mein daal diya, par board pe nahi ho paya."),
        ("setup", "Board pe nahi ho paya, aur planning doc mein nahi gaya, woh abhi set up nahi hai."),
    ],
)
async def test_the_board_didnt_work(
    room: "Room", doc: Doc, monkeypatch: pytest.MonkeyPatch, trouble: PlanningReason | None, says: str
) -> None:
    monkeypatch.setattr(orders, "HUB_SECONDS", 0.02)
    monkeypatch.setattr(orders, "StepsProposed", lambda **_: AgentChanged(at=None, state="thinking"))
    doc.troubles = [trouble]
    room.replies(both(room))
    await room.hear("{agent}, isko job bana do aur idea planning doc mein bhi daal do.", at=10)
    assert len(doc.ideas) == (trouble is None)
    assert said(room) == [says]


async def test_an_idea_without_words_isnt_put_in(room: "Room", doc: Doc) -> None:
    room.replies(plan(room, " "))
    await room.hear(PUT_IT_IN, at=10)
    assert (doc.tried, said(room)) == ([], [NOT_CLEAR])


async def test_the_meeting_goes_on_while_google_is_slow(room: "Room", doc: Doc) -> None:
    doc.answers.clear()
    room.replies(plan(room))
    room.bus.publish(room.line(PUT_IT_IN.format(agent=room.name), 10))
    await asyncio.wait_for(doc.asked.wait(), 5)
    room.bus.publish(room.line("Aur menu ka font bada karna hai.", 12, "speaker-2"))
    action: StepAction = AddCard(card="card-font", kind="idea", text="Use a bigger font")
    room.bus.publish(orders.StepsProposed(author=Author(kind="agent"), lines=("line-12",), actions=(action,)))
    await room.rest()
    assert "card-font" in room.cards
    assert "line-12" in room.store.latest().lines

    async with asyncio.timeout(5):
        await room.hear("{agent}, stop.", at=14)
    assert (said(room), doc.ideas, room.shown.agent) == ([], {}, "listening")
