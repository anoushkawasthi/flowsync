"""The board asks about a new decision that goes against an older one. Then the hand isn't raised for the same."""

from typing import TYPE_CHECKING

from buildberry.contracts.events import CallOnHand, ConflictQuestion, ConflictQuestionAsked, HandDown, OlderDecision
from buildberry.contracts.inside import ComparingDecisions, StepsProposed
from buildberry.contracts.steps import AddCard, Author

from .conftest import POSTGRES, sessions_record

if TYPE_CHECKING:
    from .conftest import OpenRoom, Room


async def settle(room: "Room") -> None:
    """Somebody makes it final that the sessions go into Redis."""
    card = AddCard(card="card-redis", kind="decision", text="Sessions in Redis")
    await room.publish(StepsProposed(author=Author(kind="person", name="Asha"), lines=(), actions=(card,)))


async def ask(room: "Room") -> None:
    shared = sessions_record().shared
    older = OlderDecision(record=POSTGRES, title=shared.title, decided_at=shared.decided_at, reason="It's Redis.")
    question = ConflictQuestion(id="question-redis", card="card-redis", against=(older,))
    await room.publish(ConflictQuestionAsked(at=0, question=question))
    assert room.shown.conflict_questions == (question,)


async def test_the_question_puts_the_hand_down(room: "Room") -> None:
    await room.raise_hand()
    await settle(room)
    assert room.hand is not None
    await room.published(HandDown)
    await ask(room)
    assert room.hand is None
    assert {down.because for down in await room.published(HandDown)} == {"settled"}
    assert [saved.outcome for saved in room.saved] == ["settled"]


async def test_the_question_comes_after_the_team_called_on_the_hand(room: "Room") -> None:
    hand = await room.raise_hand()
    await room.publish(CallOnHand(request="call", hand=hand.id))
    assert len(room.answers) == 1
    await settle(room)
    await ask(room)
    assert len(room.answers) == 1


async def test_no_hand_for_what_the_board_asks_about(room: "Room") -> None:
    await settle(room)
    await ask(room)
    await room.plan_against_it()
    await room.silence(20, 23, 30)
    assert room.hand is None
    assert room.server.judged == []


async def test_no_hand_for_it_after_a_restart_either(open_room: "OpenRoom") -> None:
    room = open_room()
    await settle(room)
    await ask(room)
    await room.stop()
    room = open_room()
    await room.plan_against_it()
    await room.silence(20, 23, 30)
    assert room.hand is None
    assert room.server.judged == []


async def test_the_hand_waits_while_a_new_decision_is_compared(room: "Room") -> None:
    await room.publish(ComparingDecisions(on=True))
    await room.plan_against_it()
    await room.hear("Aur deployment?", 16)
    await room.silence(20, 23)
    assert room.hand is None
    await room.publish(ComparingDecisions(on=False))
    assert room.hand is not None
