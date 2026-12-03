"""When something happens: the batches, what's done when Claude can't be reached, and the way to a record."""

import json
from typing import TYPE_CHECKING, Any

import pytest

from buildberry.claude.pretend import Reply
from buildberry.contracts.events import (
    AnswerFinal,
    EndMeeting,
    Heard,
    Speaker,
    Speakers,
    StartMeeting,
    StepRequest,
    UndoRequest,
)
from buildberry.contracts.steps import Withdraw

from .conftest import NOTHING

if TYPE_CHECKING:
    from .conftest import Room, Rooms

CRON = "card-a-cron-job"


async def settle_cron(room: "Room") -> None:
    """The board asks whether the cron job is final."""
    reply: dict[str, Any] = {
        "heard": [],
        "decided": [{"card": "o", "settles": "A cron job sends the reports.", "lines": ["line-1"]}],
        "new": [
            room.new("How are the reports sent?", "question", name="q"),
            room.new("A cron job", "option", name="o", about="q"),
            room.new("A queue", "option", name="p", about="q"),
            room.new("A queue needs a server", "reason", name="r", about="p", stance="rejects"),
        ],
        "changes": [],
        "withdraw": [],
    }
    await room.hear(1, "Reports cron se, queue nahi. Queue ko server chahiye. Final.", reply)
    assert len(room.questions) == 1


def lines_asked(room: "Room") -> list[list[str]]:
    return [[line["id"] for line in room.asked(number)["new"]] for number in range(len(room.server.asked))]


def found(*cards: dict[str, Any], decided: tuple[dict[str, Any], ...] = ()) -> dict[str, Any]:
    return {"heard": [], "decided": list(decided), "new": list(cards), "changes": [], "withdraw": []}


async def test_lines_are_read_at_once_and_their_cards_come_in_batches(room: "Room") -> None:
    await room.hear(1, "Ek", found(room.new("One")))
    assert "card-one" in room.cards
    room.replies(found(room.new("Two", lines=("line-2",))))
    await room.publish(room.line(2, "Do", at=13_000))
    room.replies(found(room.new("Three", lines=("line-3",))))
    await room.publish(room.line(3, "Teen", at=14_000))
    assert lines_asked(room) == [["line-1"], ["line-2"], ["line-3"]]
    assert [card["id"] for card in room.asked()["board"]] == ["card-one", "card-two"], "it knows what's held back"
    await room.silence(until=17_399)
    assert list(room.cards) == ["card-one"]
    await room.silence(until=17_400)  # five seconds after the first batch, which came at 12,400
    assert list(room.cards) == ["card-one", "card-two", "card-three"]


async def test_a_question_comes_at_once_with_its_card_and_nothing_else(room: "Room") -> None:
    await room.hear(1, "Ek", found(room.new("One")))
    cards = [
        room.new("How are the reports sent?", "question", ("line-2",), name="q"),
        room.new("A cron job", "option", ("line-2",), name="o", about="q"),
        room.new("Cron is there already", "reason", ("line-2",), name="r", about="o", stance="supports"),
        room.new("Buy a plant", lines=("line-2",), name="p"),
    ]
    settled = {"card": "o", "settles": "A cron job sends the reports.", "lines": ["line-2"]}
    room.replies(found(*cards, decided=(settled,)))
    await room.publish(room.line(2, "Reports cron se, final. Aur ek plant.", at=13_000))
    (question,) = room.questions
    assert question.card == CRON
    assert list(room.cards) == ["card-one", "card-how-are-the-reports-sent", CRON, "card-cron-is-there-already"]
    await room.silence(until=17_400)
    assert "card-buy-a-plant" in room.cards


async def test_the_lines_that_come_during_a_reading_are_read_right_after_it(room: "Room") -> None:
    settled = {"card": "o", "settles": "Dark mode is added.", "lines": ["line-1"]}
    first = found(room.new("Dark mode", name="o"), decided=(settled,))
    room.server.replies = [Reply((json.dumps(first),), pause=0.05), Reply((json.dumps(NOTHING),))]
    room.bus.publish(room.line(1, "Dark mode, final.", at=0))
    await room.rest()
    await room.publish(room.line(2, "Haan", at=100), room.line(3, "Haan haan", at=200))
    assert lines_asked(room) == [["line-1"], ["line-2", "line-3"]]
    (card,) = room.asked()["board"]
    assert (card["id"], card["asked"]) == ("card-dark-mode", True), "the hub may not have made it yet"


async def test_only_one_batch_is_on_its_way(room: "Room") -> None:
    room.server.replies = [
        Reply(('{"heard": [], "decided": [], "new": [], "changes": [], "withdraw": []}',), pause=0.05)
    ]
    for number in (1, 2, 3):
        room.bus.publish(room.line(number, "Haan"))
    await room.rest()
    assert len(room.server.asked) <= 1
    await room.silence(until=60_000)
    assert sorted(line for lines in lines_asked(room) for line in lines) == ["line-1", "line-2", "line-3"]


async def test_lines_that_may_still_change_arent_read(room: "Room") -> None:
    heard = room.line(1, "Haa")
    await room.publish(Heard(at=heard.at, line=heard.line.model_copy(update={"settled": False})))
    await room.silence(until=60_000)
    assert room.server.asked == []


async def test_lines_wait_while_claude_cant_be_reached(room: "Room") -> None:
    room.server.replies = [400]
    await room.publish(room.line(1, "Dark mode?"))
    (health,) = room.shown.health.services
    assert (health.name, health.state) == ("claude", "down")
    await room.silence(until=17_399)
    assert len(room.server.asked) == 1, "it isn't tried again and again"
    reply = {"heard": [], "decided": [], "new": [room.new("Dark mode")], "changes": [], "withdraw": []}
    await room.hear(2, "Haan", reply)
    assert lines_asked(room)[-1] == ["line-1", "line-2"]
    assert "card-dark-mode" in room.cards
    assert [service.state for service in room.shown.health.services] == ["ok"]
    assert room.shown.health.money[0].use == "building"


async def test_lines_that_never_get_a_good_reply_are_left_out(room: "Room") -> None:
    room.server.replies = [Reply(("no JSON",))]
    await room.publish(room.line(1, "Ek"))
    await room.publish(room.line(2, "Do"))
    await room.hear(3, "Teen")
    assert lines_asked(room) == [["line-1"], ["line-1", "line-2"], ["line-3"]]
    assert all(service.state == "ok" for service in room.shown.health.services), "Claude can be reached all the time"


async def test_what_was_held_back_is_shown_when_the_meeting_ends(room: "Room") -> None:
    await room.hear(1, "Ek", {"heard": [], "decided": [], "new": [room.new("One")], "changes": [], "withdraw": []})
    room.replies(found(room.new("Two", lines=("line-2",))))
    await room.publish(room.line(2, "Do", at=12_500))
    assert "card-two" not in room.cards
    await room.end()
    assert "card-two" in room.cards


async def test_final_becomes_a_record_with_the_reason_and_what_was_turned_down(room: "Room") -> None:
    await settle_cron(room)
    reply = room.a_record(
        why=[{"text": "A queue needs one more server.", "said": "Queue ko server chahiye"}],
        rejected=[{"option": "Queue", "why": "It needs a server.", "said": "queue nahi"}],
        deciding_words="reports cron se, queue nahi",
    )
    await room.answer("final", reply)
    shared, private = room.record.shared, room.record.private
    assert (shared.id, shared.status, shared.why) == (
        "decision-reports-by-cron-job",
        "final",
        "A queue needs one more server.",
    )
    assert [one.option for one in shared.rejected] == ["Queue"]
    assert private.confirmed_by == "Asha"
    assert private.moment is not None
    assert (private.moment.words, private.moment.start) == ("Reports cron se, queue nahi", 10_000)
    assert room.cards[CRON].record == shared.id
    question = room.cards["card-how-are-the-reports-sent"]
    assert question.status == "done"
    (link,) = [link for link in room.shown.board.links if link.kind == "answers"]
    assert (link.source, link.target) == (CRON, question.id)
    assert len(room.server.asked) == 2, "the steps that follow from the record don't write it again"


@pytest.mark.parametrize("choice", ["idea", "not_a_decision"])
async def test_no_other_answer_makes_a_record(room: "Room", choice: Any) -> None:
    await settle_cron(room)
    await room.answer(choice)
    assert room.engine.records() == {}
    assert len(room.server.asked) == 1


async def test_a_final_answer_isnt_lost_when_claude_cant_be_reached(room: "Room") -> None:
    await settle_cron(room)
    room.server.replies = [400]
    (question,) = room.questions
    await room.publish(AnswerFinal(request="a", question=question.id, answer="final"))
    shared = room.record.shared
    assert (shared.title, shared.status) == ("A cron job", "final")
    assert [(one.option, one.why) for one in shared.rejected] == [("A queue", "A queue needs a server.")]
    assert room.cards[CRON].record == shared.id


async def test_a_condition_that_comes_later_gets_into_the_record(room: "Room") -> None:
    await settle_cron(room)
    await room.answer("final")
    before = room.record
    reason = room.new("Works below 50 reports a day", "reason", ("line-2",), about=CRON, stance="supports")
    condition = {
        "text": "While there are fewer than 50 reports a day.",
        "said": "pachaas se kam",
        "kind": "number",
        "what": "reports a day",
        "comparison": "below",
        "value": "50",
    }
    reply = {"heard": [], "decided": [], "new": [reason], "changes": [], "withdraw": []}
    again = room.a_record(title="Another title", conditions=[condition], deciding_line="line-2")
    await room.hear(2, "Jab tak pachaas se kam hain.", reply, again)
    after = room.record
    assert after.shared.id == before.shared.id
    assert [one.text for one in after.shared.conditions] == ["While there are fewer than 50 reports a day."]
    assert after.private.moment == before.private.moment, "its clip may have been cut"
    assert (after.shared.decided_at, after.shared.status) == (before.shared.decided_at, "final")


async def test_the_record_follows_what_people_do_on_the_board(room: "Room") -> None:
    await settle_cron(room)
    await room.answer("final")
    final = next(
        step.number for step in room.engine._state.steps if getattr(step.action, "changes", None) and step.lines
    )
    await room.publish(UndoRequest(request="undo", step=final))
    assert room.record.shared.status == "idea"
    assert room.cards["card-how-are-the-reports-sent"].status == "open"
    undo = room.shown.board.last_step
    while room.engine._state.steps[undo - 1].author.kind != "person":
        undo -= 1
    await room.publish(UndoRequest(request="redo", step=undo))
    assert room.record.shared.status == "final"
    assert room.cards["card-how-are-the-reports-sent"].status == "done"
    await room.publish(StepRequest(request="drop", actions=(Withdraw(target=CRON, why="No reports"),)))
    assert room.record.shared.status == "withdrawn"
    assert len(room.server.asked) == 2


async def test_a_voice_that_gets_its_name_later(room: "Room") -> None:
    await settle_cron(room)
    await room.answer("final")
    assert room.record.private.moment is not None
    assert room.record.private.moment.speaker is None
    await room.publish(Speakers(at=None, speakers=(Speaker(id="speaker-1", name="Kabir"),)))
    assert room.record.private.moment.speaker == "Kabir"


async def test_it_goes_on_after_the_program_was_stopped(rooms: "Rooms") -> None:
    room = rooms.open()
    await settle_cron(room)
    await room.stop()
    room = rooms.open()
    await room.hear(2, "Haan.")
    assert lines_asked(room) == [["line-2"]]
    assert [line["id"] for line in room.asked()["before"]] == ["line-1"]
    await room.answer("final")
    assert room.record.shared.status == "final"


async def test_a_question_can_be_answered_after_the_meeting(rooms: "Rooms") -> None:
    room = rooms.open()
    await settle_cron(room)
    await room.hear(2, "Haan.")
    await room.end()
    await room.stop()
    room = rooms.open()
    await room.answer("final")
    assert len(room.server.asked) == 1, "only the record is written, and no line is read again"
    assert room.cards[CRON].record == room.record.shared.id


async def test_a_reply_for_the_last_meeting_changes_nothing_in_the_next(room: "Room") -> None:
    reply = '{"heard": [], "decided": [], "new": [%s], "changes": [], "withdraw": []}'
    room.server.replies = [Reply((reply % json.dumps(room.new("Old")),), pause=0.05)]
    room.bus.publish(room.line(1, "Purana"))
    await room.rest()
    room.bus.publish(EndMeeting(request="end"))
    room.bus.publish(StartMeeting(request="start", mode="table", title="Next", everyone_agreed=True))
    await room.rest()
    await room.publish(room.line(1, "Naya", at=0).model_copy(update={"at": 100}))
    assert room.shown.meeting is not None
    assert room.shown.meeting.title == "Next"
    assert lines_asked(room) == [["line-1"], ["line-1"]]
    assert [line["text"] for line in room.asked()["new"]] == ["Naya"]
    assert len(room.cards) == 1, "the pretend Claude gives the same reply to both, and only the second counts"
