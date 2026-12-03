"""When a question comes, and when none does."""

from typing import TYPE_CHECKING

import pytest

from buildberry.claude.pretend import Reply
from buildberry.contracts.events import (
    AnswerConflict,
    ConflictQuestion,
    ConflictQuestionAsked,
    FinalQuestion,
    FinalQuestionAsked,
    OlderDecision,
)
from buildberry.contracts.events import AnswerFinal as Answer
from buildberry.contracts.inside import StepsProposed
from buildberry.contracts.steps import AddCard, Author, CardChanges, ChangeCard, Withdraw
from buildberry.notes import follow as writing

from .conftest import GRAPHQL, REST, against, decided

if TYPE_CHECKING:
    from .conftest import Room

EARLIER = "decision-rest-for-the-api"
LATER = "decision-graphql-for-everything"


async def graphql_is_final(room: "Room") -> None:
    await room.add("graphql", GRAPHQL)
    await room.settle("graphql")


@pytest.mark.parametrize(
    "reply",
    [{"against": []}, against(EARLIER, sure=False), against("decision-made-up"), Reply(("not JSON",)), 500],
    ids=["fine", "unsure", "a decision that doesn't exist", "not JSON", "no reply"],
)
async def test_nothing_is_asked_unless_its_clear(room: "Room", reply: object) -> None:
    room.judge.replies_to[GRAPHQL] = reply
    await room.write(decided(REST))
    await graphql_is_final(room)
    await room.until(lambda: GRAPHQL in room.judge.judged)
    await room.quiet()
    assert room.questions == ()
    assert room.cards["graphql"].status == "final"


async def test_what_the_judge_is_unsure_of_gets_a_second_look(room: "Room") -> None:
    room.judge.replies_to[GRAPHQL] = against(EARLIER, sure=False)
    room.judge.looks[REST] = {"reason": "The API can't be both.", "clash": True}
    await room.write(decided(REST), decided("Tabs"))
    await graphql_is_final(room)
    await room.until(lambda: room.questions)
    assert [(older.record, older.reason) for older in room.question.against] == [(EARLIER, "The API can't be both.")]
    assert room.judge.looked_at == [REST]  # and at nothing else


async def test_a_sure_clash_needs_no_second_look(room: "Room") -> None:
    await room.rest_then_graphql()
    assert room.judge.looked_at == []


@pytest.mark.parametrize("look", [Reply(("not JSON",)), 500], ids=["not JSON", "no reply"])
async def test_a_failed_second_look_leaves_what_the_judge_is_sure_of(room: "Room", look: object) -> None:
    unsure = against("decision-json", sure=False)["against"]
    room.judge.replies_to[GRAPHQL] = {"against": against(EARLIER)["against"] + unsure}
    room.judge.replies_to[GRAPHQL]["against"][1]["decision_words"] = "JSON"
    room.judge.looks["JSON"] = look
    await room.write(decided(REST), decided("JSON"))
    await graphql_is_final(room)
    await room.until(lambda: room.questions)
    assert [older.record for older in room.question.against] == [EARLIER]
    assert "JSON" in room.judge.looked_at


async def test_the_first_decision_costs_nothing(room: "Room") -> None:
    await graphql_is_final(room)
    await room.quiet()
    assert room.judge.judged == []


async def test_only_final_decisions_are_compared(room: "Room") -> None:
    replaced = {"status": "replaced", "replaced_by": EARLIER}
    await room.write(decided(REST), decided("SOAP", **replaced), decided("An idea", status="idea"))
    await graphql_is_final(room)
    await room.until(lambda: room.questions)
    assert room.judge.compared_with == [[EARLIER]]


async def test_an_idea_isnt_compared(room: "Room") -> None:
    await room.write(decided(REST))
    await room.add("graphql", GRAPHQL)
    await room.quiet()
    assert room.judge.judged == []


async def test_the_answer_to_final_or_just_an_idea_is_a_tap_on_final_too(room: "Room") -> None:
    await room.write(decided(REST))
    await room.add("graphql", GRAPHQL)
    asked = FinalQuestion(id="question-1", card="card-graphql", text=GRAPHQL, lines=())
    await room.publish(FinalQuestionAsked(at=0, question=asked))
    await room.publish(Answer(request="yes", by="Asha", question="question-1", answer="final"))
    await room.until(lambda: room.questions)
    assert room.question.card == "card-graphql"


async def test_an_order_by_voice_is_a_tap_on_final_too(room: "Room") -> None:
    await room.write(decided(REST))
    await room.add("graphql", GRAPHQL)
    final = ChangeCard(card="card-graphql", changes=CardChanges(kind="decision"))
    await room.publish(StepsProposed(author=Author(kind="person", name="Asha"), lines=(), actions=(final,)))
    await room.until(lambda: room.questions)


async def test_an_order_that_replaces_an_earlier_decision_leaves_nothing_to_ask(room: "Room") -> None:
    await room.write(decided(REST))
    await room.add("graphql", GRAPHQL)
    final = ChangeCard(card="card-graphql", changes=CardChanges(kind="decision"))
    shared = decided(REST).shared
    older = OlderDecision(record=EARLIER, title=REST, decided_at=shared.decided_at, reason="GraphQL takes its place.")
    question = ConflictQuestion(id="question-ordered", card="card-graphql", against=(older,))
    await room.publish(
        StepsProposed(author=Author(kind="person", name="Asha"), lines=(), actions=(final,)),
        ConflictQuestionAsked(at=None, question=question),
        AnswerConflict(request="ordered", by="Asha", question=question.id, answer="replace"),
    )
    await room.saved_everywhere(
        lambda records: (
            {"rest-for-the-api", "graphql-for-everything"} <= records.keys()
            and records["rest-for-the-api"].status == "replaced"
            and records["graphql-for-everything"].replaces == (EARLIER,)
            and records["graphql-for-everything"].status == "final"
        )
    )
    assert room.questions == () and room.judge.judged == []


async def test_bringing_an_earlier_decision_onto_the_board_settles_nothing(room: "Room") -> None:
    await room.write(decided(REST), decided(GRAPHQL))
    await room.step(AddCard(card="card-graphql", kind="decision", text=GRAPHQL, record=LATER))
    await room.quiet()
    assert room.judge.judged == []


async def test_two_that_are_settled_at_once_give_one_question(room: "Room", monkeypatch: pytest.MonkeyPatch) -> None:
    """The newer one asks. It waits until the other one has its record."""
    monkeypatch.setattr(writing, "TOGETHER", 0.2)
    room.judge.replies_to[REST] = against(LATER, decision_words="GraphQL", said_words="REST")
    await room.add("rest", REST)
    await room.add("graphql", GRAPHQL)
    await room.step(
        ChangeCard(card="card-rest", changes=CardChanges(kind="decision")),
        ChangeCard(card="card-graphql", changes=CardChanges(kind="decision")),
    )
    await room.until(lambda: room.questions)
    await room.quiet()
    assert room.question.card == "card-graphql"
    assert room.judge.judged == [GRAPHQL]


async def test_a_card_that_was_taken_back_meanwhile_isnt_asked_about(room: "Room") -> None:
    await room.write(decided(REST))
    room.judge.goes_on.clear()
    await graphql_is_final(room)
    await room.until(lambda: room.judge.judged)
    await room.step(Withdraw(target="card-graphql", why="A slip"))
    room.judge.goes_on.set()
    await room.quiet()
    assert room.questions == ()


async def test_a_question_goes_even_before_the_record_is_written(room: "Room", monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(writing, "TOGETHER", 60)
    await room.write(decided(REST))
    await graphql_is_final(room)
    await room.until(lambda: room.questions)
    await room.step(Withdraw(target="card-graphql", why="A slip"))
    assert room.questions == ()


async def test_a_card_that_was_edited_meanwhile_is_compared_again(room: "Room") -> None:
    await room.write(decided(REST))
    room.judge.goes_on.clear()
    await graphql_is_final(room)
    await room.until(lambda: room.judge.judged)
    await room.step(ChangeCard(card="card-graphql", changes=CardChanges(text="Dark mode for the shop")))
    room.judge.goes_on.set()
    await room.until(lambda: len(room.judge.judged) == 2)
    await room.quiet()
    assert room.judge.judged == [GRAPHQL, "Dark mode for the shop"]
    assert room.questions == ()


async def test_making_it_final_again_after_cancel_asks_again(room: "Room") -> None:
    await room.rest_then_graphql()
    await room.answer("cancel")
    await room.quiet()
    await room.settle("graphql")
    await room.until(lambda: room.questions)
    assert room.question.card == "card-graphql"


async def test_the_card_is_final_while_the_judge_reads(room: "Room") -> None:
    await room.write(decided(REST))
    room.judge.goes_on.clear()
    await graphql_is_final(room)
    assert room.cards["graphql"].status == "final"
    await room.until(lambda: "graphql-for-everything" in room.repo)
    assert room.questions == ()
    room.judge.goes_on.set()
    await room.until(lambda: room.questions)
