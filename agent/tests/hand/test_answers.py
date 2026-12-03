"""What an answer does to the hand: it depends on whether it was asked for before or after the proposal."""

from typing import TYPE_CHECKING, Literal

import pytest

from buildberry.contracts.events import AgentChanged, Answer, AnswerGiven, Ask

from .conftest import PLAN, POSTGRES, SENTENCE, against

if TYPE_CHECKING:
    from .conftest import Room

SUMMARY = "ab tak ki poori summary do."
WHY = "Redis kyun reject kiya tha?"


async def answer(room: "Room", question: str, voice: Literal["off", "speaking", "finished", "cut_off"] = "off") -> None:
    given = Answer(
        id="answer-one",
        question=question,
        hand=None,
        text="Sessions Postgres mein hain.",
        records=("decision-dark-mode", POSTGRES),
        clip=None,
        voice=voice,
        said="" if voice == "off" else "Sessions",
    )
    await room.publish(AnswerGiven(at=None, answer=given))


async def agent_is(room: "Room", state: Literal["speaking", "listening"]) -> None:
    await room.publish(AgentChanged(at=None, state=state))


@pytest.mark.parametrize(
    "lines",
    [
        (f"{{agent}}, {SUMMARY} Accha, {PLAN}",),
        (f"{{agent}}, {SUMMARY}", f"Accha, {PLAN}"),
        ("{agent}, ab tak ki", "poori summary do.", f"Accha, {PLAN}"),
    ],
)
@pytest.mark.parametrize("end", ["finished", "cut_off"])
async def test_an_answer_asked_for_before_the_proposal_leaves_the_hand_alone(
    room: "Room", lines: tuple[str, ...], end: Literal["finished", "cut_off"]
) -> None:
    for place, text in enumerate(lines):
        if place == len(lines) - 1:
            room.server.judge = [against(), {"against": []}]
        await room.hear(text, 10 + 2 * place)
    await answer(room, SUMMARY)
    await agent_is(room, "speaking")
    await answer(room, SUMMARY, "speaking")
    await room.silence(17, 20, 24, 27)
    assert len(room.server.looked) == 1
    assert room.hand is None, "it's still speaking"
    await answer(room, SUMMARY, end)
    await agent_is(room, "listening")
    await room.silence(28)
    assert room.hand is not None
    assert (room.hand.record, room.hand.sentence) == (POSTGRES, SENTENCE)


async def test_a_typed_question_from_before_the_proposal_leaves_the_hand_alone(room: "Room") -> None:
    await room.silence(8)
    await room.publish(Ask(request="typed", text="Summary?"))
    await room.plan_against_it()
    await answer(room, "Summary?")
    await room.silence(20, 25)
    assert room.hand is not None


@pytest.mark.parametrize(
    "lines",
    [(PLAN, f"{{agent}}, {WHY}"), (f"{PLAN} {{agent}}, {WHY}",), (PLAN, "{agent}, Redis", "kyun reject kiya tha?")],
)
async def test_a_question_after_the_proposal_keeps_the_hand_down(room: "Room", lines: tuple[str, ...]) -> None:
    room.server.judge = [against(), {"against": []}]
    for place, text in enumerate(lines):
        await room.hear(text, 10 + 2 * place)
    await answer(room, WHY)
    await room.silence(20, 25, 30)
    assert room.saved == []


async def test_it_stays_down_when_the_conflict_is_found_after_the_answer(room: "Room") -> None:
    await room.hear("Login thoda slow hai.", 8)  # the next batch is some seconds away
    room.server.judge = [against(), {"against": []}]
    await room.hear(PLAN, 10)
    await room.hear(f"{{agent}}, {WHY}", 12)
    assert len(room.server.judged) == 1
    await answer(room, WHY)
    await room.silence(14, 20, 25, 30)
    assert len(room.server.judged) == 2
    assert room.saved == []


async def test_a_question_after_the_proposal_lowers_the_hand(room: "Room") -> None:
    await room.raise_hand()
    await room.hear(f"{{agent}}, {WHY}", 30)
    await answer(room, WHY)
    assert [saved.outcome for saved in room.saved] == ["settled"]


async def test_the_same_answer_again_changes_nothing(room: "Room") -> None:
    await room.hear(f"{{agent}}, {WHY}", 2)
    await answer(room, WHY)
    await room.plan_against_it()
    await answer(room, WHY, "speaking")
    await room.silence(20, 25)
    assert room.hand is not None
    await answer(room, WHY, "finished")
    assert room.hand is not None


async def test_a_long_answer_doesnt_make_a_conflict_too_old(room: "Room") -> None:
    await room.hear(f"{{agent}}, {SUMMARY}", 5)
    await agent_is(room, "speaking")
    await room.plan_against_it()
    await answer(room, SUMMARY)
    await room.silence(20, 40, 60, 80)
    assert room.hand is None
    await agent_is(room, "listening")
    assert room.hand is not None


async def test_the_time_around_a_long_answer_still_counts(room: "Room") -> None:
    await room.plan_against_it()
    await agent_is(room, "speaking")
    await room.silence(20, 80)
    await room.hear("Aur", 82, settled=False)
    await agent_is(room, "listening")
    for at in range(85, 136, 3):
        await room.hear("Aur", at, settled=False)
    await room.hear("Aur deployment?", 136)
    await room.silence(140, 145)
    assert room.saved == []
