"""Jobs that are ticked outside the board."""

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from buildberry.contracts.events import Meeting, StepMade, StepRequest, UndoRequest
from buildberry.contracts.steps import AddCard, Author, Step
from buildberry.hub.state import State
from buildberry.hub.ticks import JobTicked, JobTickTaken

if TYPE_CHECKING:
    from .conftest import Hub, OpenPage

JOB = AddCard(card="card-login", kind="job", text="Build the login page", owner="Kunal")


def status(hub: "Hub", meeting: str, card: str = "card-login") -> Any:
    found = hub.engine.meeting(meeting)
    assert found
    return next(one.status for one in found.board.cards if one.id == card)


async def test_a_tick_is_a_persons_step_and_can_be_undone(hub: "Hub", page: "OpenPage") -> None:
    meeting = page.shown["meeting"]["id"]
    await hub.ask(page, StepRequest, by="Asha", actions=(JOB,))
    tick = JobTicked(meeting=meeting, card="card-login", done=True)
    await hub.said()
    await hub.publish(tick, tick)
    (made,) = await hub.said(StepMade)
    assert (made.step.author.kind, made.step.author.name) == ("person", None)
    page.catch_up()
    assert page.shown["cards"]["card-login"]["status"] == "done"

    await hub.ask(page, UndoRequest, by="Asha", step=made.step.number)
    assert page.shown["cards"]["card-login"]["status"] == "open"


async def test_a_tick_in_an_earlier_meeting_leaves_the_one_that_is_on_alone(hub: "Hub", page: "OpenPage") -> None:
    earlier = Meeting(
        id="meeting-earlier",
        title="Earlier",
        mode="table",
        people=(),
        words=(),
        began_at=datetime(2026, 12, 1, tzinfo=UTC),
        length=5000,
    )
    state = State(meeting=earlier)
    step = Step(number=1, at=1000, author=Author(kind="agent"), lines=(), action=JOB)
    state.replay.apply(step)
    state.steps.append(step)
    with hub.store.in_one_piece():
        hub.store.save(State(), state)
    await hub.ask(page, StepRequest, by="Asha", actions=(JOB,))
    await hub.said()

    await hub.publish(JobTicked(meeting="meeting-earlier", card="card-login", done=True))
    (said,) = await hub.said(StepMade, JobTickTaken)
    assert said.taken
    assert status(hub, "meeting-earlier") == "done"
    assert status(hub, page.shown["meeting"]["id"]) == "open"

    await hub.publish(JobTicked(meeting="meeting-earlier", card="card-login", done=False))
    assert status(hub, "meeting-earlier") == "open"


async def test_a_tick_on_something_that_is_no_job(hub: "Hub", page: "OpenPage") -> None:
    meeting = page.shown["meeting"]["id"]
    await hub.ask(page, StepRequest, by="Asha", actions=(AddCard(card="card-q", kind="question", text="Which maps?"),))
    await hub.said()
    for where, card in ((meeting, "card-q"), (meeting, "card-none"), ("meeting-none", "card-q")):
        await hub.publish(JobTicked(meeting=where, card=card, done=True))
        (said,) = await hub.said(StepMade, JobTickTaken)
        assert not said.taken
    assert status(hub, meeting, "card-q") == "open"
