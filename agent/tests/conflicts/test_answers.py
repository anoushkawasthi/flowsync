"""What each answer does on the board, in the records and in the project's repo, and how it's undone."""

from typing import TYPE_CHECKING

import pytest

from buildberry.contracts.events import AnswerConflict
from buildberry.contracts.pr_check import ChangedFile, ChangedLine, PullRequestCheck
from buildberry.contracts.steps import Author, CardChanges, ChangeCard, Withdraw
from buildberry.judge import judge_change

from .conftest import GRAPHQL, REST, against, decided

if TYPE_CHECKING:
    from .conftest import OpenRoom, Room

KABIR = Author(kind="person", name="Kabir")
OLD, NEW = "rest-for-the-api", "graphql-for-everything"


async def test_one_question_comes_after_the_tap(room: "Room") -> None:
    page = room.open_page()
    await room.rest_then_graphql()
    (older,) = room.question.against
    assert room.question.card == "card-graphql"
    assert (older.record, older.title) == (f"decision-{OLD}", REST)
    assert older.decided_at == room.records[OLD].decided_at
    assert older.reason == "One is REST, the other GraphQL."
    assert room.cards["graphql"].status == "final"  # the board didn't wait, and nothing was decided for them
    assert room.records[OLD].status == room.records[NEW].status == "final"
    assert room.links == []
    assert len(page.about("conflict_question")) == 1
    assert room.judge.judged == [GRAPHQL]


async def test_replace(room: "Room") -> None:
    await room.rest_then_graphql()
    await room.answer("replace")
    assert room.questions == ()
    assert room.cards["rest"].status == "replaced"
    assert room.cards["graphql"].status == "final"
    (link,) = room.links
    assert (link.kind, link.source, link.target) == ("replaces", "card-graphql", "card-rest")
    assert link.author == KABIR
    await room.saved_everywhere(
        lambda records: (
            records[OLD].status == "replaced"
            and records[OLD].replaced_by == f"decision-{NEW}"
            and records[NEW].status == "final"
            and records[NEW].replaces == (f"decision-{OLD}",)
        )
    )


async def test_keep_both(room: "Room") -> None:
    await room.rest_then_graphql()
    await room.answer("keep_both")
    assert room.questions == ()
    assert room.cards["rest"].status == room.cards["graphql"].status == "final"
    (link,) = room.links
    assert (link.kind, link.source, link.target) == ("conflicts_with", "card-graphql", "card-rest")
    await room.saved_everywhere(
        lambda records: (
            records[OLD].conflicts_with == (f"decision-{NEW}",)
            and records[NEW].conflicts_with == (f"decision-{OLD}",)
            and records[OLD].status == records[NEW].status == "final"
        )
    )


async def test_it_isnt_asked_again_after_keep_both(room: "Room") -> None:
    await room.rest_then_graphql()
    await room.answer("keep_both")
    await room.saved_everywhere(lambda records: records[NEW].conflicts_with)
    await room.step(ChangeCard(card="card-graphql", changes=CardChanges(kind="idea")))
    await room.settle("graphql")
    await room.step(ChangeCard(card="card-rest", changes=CardChanges(kind="idea")))
    await room.settle("rest")
    assert room.questions == ()
    assert room.judge.judged == [GRAPHQL]


async def test_cancel(room: "Room") -> None:
    await room.rest_then_graphql()
    await room.answer("cancel")
    assert room.questions == ()
    assert (room.cards["graphql"].kind, room.cards["graphql"].withdrawn) == ("idea", None)
    assert room.cards["rest"].status == "final"
    assert room.links == []
    await room.saved_everywhere(lambda records: records[OLD].status == "final" and records[NEW].status == "idea")


async def test_cancel_keeps_what_was_edited_since(room: "Room") -> None:
    await room.rest_then_graphql()
    await room.step(ChangeCard(card="card-graphql", changes=CardChanges(owner="Kabir")))
    await room.answer("cancel")
    assert (room.cards["graphql"].kind, room.cards["graphql"].owner) == ("idea", "Kabir")


async def test_cancel_takes_off_a_card_that_was_added_as_a_decision(room: "Room") -> None:
    await room.write(decided(REST))
    await room.add("graphql", GRAPHQL, kind="decision")
    await room.until(lambda: room.questions and NEW in room.repo)
    await room.answer("cancel")
    assert room.cards["graphql"].withdrawn is not None
    await room.saved_everywhere(lambda records: records[NEW].status == "withdrawn" and records[OLD].status == "final")


async def test_cancel_before_the_record_is_written(room: "Room") -> None:
    """The record is only written if the card is still a decision then."""
    await room.write(decided(REST))
    await room.add("graphql", GRAPHQL)
    await room.settle("graphql")
    await room.until(lambda: room.questions)
    await room.answer("cancel")
    await room.quiet()
    assert NEW not in room.records or room.records[NEW].status == "idea"


@pytest.mark.parametrize("answer", ["replace", "keep_both", "cancel"])
async def test_any_step_of_the_answer_undoes_it_and_undoing_that_brings_it_back(room: "Room", answer: str) -> None:
    await room.rest_then_graphql()
    question, before = room.question, room.last_step
    await room.answer(answer)  # type: ignore[arg-type]
    await room.quiet()
    page = room.open_page()

    async def undone() -> None:
        assert room.question == question
        assert room.cards["rest"].status == room.cards["graphql"].status == "final"
        assert room.links == []
        await room.saved_everywhere(
            lambda records: all(
                (one.status, one.replaces, one.replaced_by, one.conflicts_with) == ("final", (), None, ())
                for one in records.values()
            )
        )

    steps = room.last_step
    await room.undo(before + 1)
    assert room.last_step - steps >= 1
    await undone()
    await room.undo(steps + 1)
    assert room.questions == ()
    assert room.cards["rest"].status == ("replaced" if answer == "replace" else "final")
    assert room.cards["graphql"].kind == ("idea" if answer == "cancel" else "decision")
    assert [link.kind for link in room.links] == {"replace": ["replaces"], "keep_both": ["conflicts_with"]}.get(
        answer, []
    )
    told = page.about("conflict_question", "conflict_answer")
    assert [event["type"] for event in told] == ["conflict_question", "conflict_answer"]
    assert told[1]["answer"] == answer
    assert page.refusals == []


async def test_after_an_undo_they_can_answer_something_else(room: "Room") -> None:
    await room.rest_then_graphql()
    before = room.last_step
    await room.answer("replace")
    await room.undo(before + 2)
    await room.answer("keep_both")
    assert [link.kind for link in room.links] == ["conflicts_with"]
    await room.saved_everywhere(
        lambda records: (
            (records[OLD].status, records[OLD].replaced_by) == ("final", None)
            and records[NEW].replaces == ()
            and records[NEW].conflicts_with == (f"decision-{OLD}",)
        )
    )


async def test_a_decision_from_an_earlier_meeting_comes_onto_the_board(room: "Room") -> None:
    """Then the link has two ends, and the answer can be undone."""
    await room.write(decided(REST))
    await room.add("graphql", GRAPHQL)
    await room.settle("graphql")
    await room.until(lambda: room.questions and NEW in room.repo)
    assert room.question.against[0].decided_at == decided(REST).shared.decided_at
    assert OLD not in room.cards
    await room.answer("replace")
    assert (room.cards[OLD].text, room.cards[OLD].status) == (REST, "replaced")
    await room.saved_everywhere(
        lambda records: records[OLD].replaced_by == f"decision-{NEW}" and records[NEW].replaces == (f"decision-{OLD}",)
    )
    assert room.records[OLD].meeting_id == "meeting-earlier"

    await room.undo(room.last_step)
    assert room.cards[OLD].status == "final"
    assert len(room.questions) == 1
    await room.saved_everywhere(lambda records: records[OLD].status == "final" and records[NEW].replaces == ())


async def test_taking_an_earlier_decision_off_the_board_leaves_it_final(room: "Room") -> None:
    await room.write(decided(REST))
    await room.add("graphql", GRAPHQL)
    await room.settle("graphql")
    await room.until(lambda: room.questions and NEW in room.repo)
    added = room.last_step + 1
    await room.answer("keep_both")
    await room.undo(room.last_step)
    await room.undo(added)
    assert room.cards[OLD].withdrawn is not None
    await room.quiet()
    assert room.records[OLD].status == "final"


async def test_one_question_and_one_answer_for_several_older_decisions(room: "Room") -> None:
    room.judge.replies_to[GRAPHQL] = against("decision-rest-for-the-api", "decision-rest-clients-only")
    await room.write(decided(REST), decided("REST clients only"), decided("Logs in UTC"))
    await room.add("graphql", GRAPHQL)
    await room.settle("graphql")
    await room.until(lambda: room.questions and NEW in room.repo)
    assert {one.title for one in room.question.against} == {REST, "REST clients only"}
    await room.answer("replace")
    await room.saved_everywhere(
        lambda records: (
            set(records[NEW].replaces) == {f"decision-{OLD}", "decision-rest-clients-only"}
            and records["rest-clients-only"].replaced_by == f"decision-{NEW}"
            and records["logs-in-utc"].status == "final"
        )
    )


# Pages


async def test_two_pages_see_the_question_and_the_answer(room: "Room") -> None:
    first, second = room.open_page(), room.open_page()
    await room.rest_then_graphql()
    await room.answer("replace", first)
    for page in (first, second):
        asked, answered = page.about("conflict_question", "conflict_answer")
        assert answered["question"] == asked["question"]["id"]
        assert answered["answer"] == "replace"
        assert page.refusals == []


async def test_of_two_answers_the_first_counts(room: "Room") -> None:
    first, second = room.open_page(), room.open_page()
    await room.rest_then_graphql()
    question = room.question.id
    for page, name, answer in ((first, "Asha", "keep_both"), (second, "Kabir", "cancel")):
        request = AnswerConflict(request=f"tap-{name}", by=name, question=question, answer=answer)  # type: ignore[arg-type]
        room.engine.read(page.page, request.model_dump_json())
    await room.quiet()
    assert first.refusals == []
    (refused,) = second.refusals
    assert (refused.request, refused.because) == ("tap-Kabir", "not_found")
    assert refused.message == "That question is already closed."
    assert [link.kind for link in room.links] == ["conflicts_with"]
    assert room.cards["graphql"].status == "final"


async def test_a_page_that_comes_later_gets_the_open_question_even_after_a_restart(open_room: "OpenRoom") -> None:
    room = open_room()
    await room.quiet()
    await room.rest_then_graphql()
    question = room.question
    (snapshot,) = room.open_page().about("snapshot")
    assert [one["id"] for one in snapshot["conflict_questions"]] == [question.id]
    await room.stop()

    room = open_room()
    await room.quiet()
    assert room.question == question
    before = room.last_step
    await room.answer("replace")
    await room.saved_everywhere(lambda records: records[OLD].status == "replaced")
    await room.stop()

    room = open_room()
    await room.quiet()
    assert room.questions == ()
    await room.undo(before + 1)
    assert room.question == question
    assert room.cards["rest"].status == "final"


async def test_the_question_goes_when_the_new_decision_does(room: "Room") -> None:
    page = room.open_page()
    await room.rest_then_graphql()
    await room.step(Withdraw(target="card-graphql", why="A slip"))
    assert room.questions == ()
    assert [event["answer"] for event in page.about("conflict_answer")] == [None]


async def test_the_question_goes_when_the_older_decision_does(room: "Room") -> None:
    await room.rest_then_graphql()
    await room.step(Withdraw(target="card-rest", why="Old"))
    assert room.questions == ()


# What follows for the pull request check


async def test_the_pull_request_check_no_longer_compares_with_a_replaced_decision(room: "Room") -> None:
    await room.rest_then_graphql()
    await room.answer("replace")
    await room.saved_everywhere(lambda records: records[OLD].status == "replaced")
    line = ChangedLine(kind="added", number=1, text="router.get('/orders')")
    change = PullRequestCheck(
        repo="example/shop",
        number=1,
        title="Orders",
        body="",
        base="a" * 40,
        head="b" * 40,
        files=(ChangedFile(path="api.py", change="added", lines=(line,), complete=True),),
        decisions=tuple(room.repo.values()),
    )
    assert {one.id: one.status for one in change.decisions}[f"decision-{OLD}"] == "replaced"
    async with room.judge.claude() as claude:
        await judge_change(claude, change)
    assert room.judge.compared_with[-1] == [f"decision-{NEW}"]
