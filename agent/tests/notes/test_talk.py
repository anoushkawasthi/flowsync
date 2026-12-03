"""What becomes of Claude's replies to the talk: what's made up is left out, and the rest lands on the board."""

from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

import pytest

from buildberry.brand import brand
from buildberry.contracts.decision import DecisionRecord, PrivateDecision, SharedDecision
from buildberry.contracts.events import StepRequest
from buildberry.contracts.inside import RecordWritten
from buildberry.contracts.steps import CardChanges, ChangeCard
from buildberry.notes.dialogue import BEGAN_AT

if TYPE_CHECKING:
    from .conftest import Room


def decided(card: str, *lines: str) -> list[dict[str, Any]]:
    return [{"card": card, "settles": "The reports are sent by a cron job.", "lines": list(lines)}]


async def test_each_card_points_to_exactly_the_lines_it_came_from(room: "Room") -> None:
    question = room.new("How are the reports sent?", "question", ("line-1",), name="q")
    option = room.new("Send the reports with a cron job", "option", ("line-2",), name="o", about="q")
    reason = room.new("Cron is there already", "reason", ("line-1", "line-2"), about="o", stance="supports")
    await room.hear(1, "Reports kaise bhejein?")
    await room.hear(2, "Cron job se, woh already hai.", {"new": [reason, option, question]} | NOTHING_ELSE)
    cards = room.cards
    assert {name: card.lines for name, card in cards.items()} == {
        "card-how-are-the-reports-sent": ("line-1",),
        "card-send-the-reports-with-a-cron-job": ("line-2",),
        "card-cron-is-there-already": ("line-1", "line-2"),
    }
    assert cards["card-send-the-reports-with-a-cron-job"].parent == "card-how-are-the-reports-sent"
    (link,) = room.shown.board.links
    assert (link.kind, link.source, link.target) == (
        "supports",
        "card-cron-is-there-already",
        "card-send-the-reports-with-a-cron-job",
    )


async def test_lines_that_were_read_before_give_no_new_card(room: "Room") -> None:
    again = room.new("Send the reports every morning", "idea", ("line-1",), name="i")
    await room.hear(1, "Reports roz subah bhejte hain.")
    await room.hear(2, "Haan, dekhte hain.", {"new": [again]} | NOTHING_ELSE)
    assert room.cards == {}


NOTHING_ELSE: dict[str, Any] = {"heard": [], "decided": [], "changes": [], "withdraw": []}


async def test_a_card_that_rests_on_nothing_real_is_left_out_and_counted(room: "Room") -> None:
    made_up_line = room.new("Made up", lines=("line-99",))
    about_nothing = room.new("It's fast", "reason", about="card-nowhere", stance="supports")
    real = room.new("Dark mode", lines=("line-1", "line-98"))
    await room.hear(1, "Dark mode?", {"new": [made_up_line, about_nothing, real]} | NOTHING_ELSE)
    assert {name: card.lines for name, card in room.cards.items()} == {"card-dark-mode": ("line-1",)}
    assert {one.value for one in room.server.traces[-1].dropped} == {"line-99", "line-98", "card-nowhere"}


@pytest.mark.parametrize(
    ("owner", "found"),
    [("asha", "Asha"), ("Rohan", "Rohan"), ("Vikram", None), (brand().agent.name, None), (None, None)],
)
async def test_an_owner_is_in_the_meeting_or_was_named(room: "Room", owner: str | None, found: str | None) -> None:
    job = room.new("Write the docs", "job", owner=owner, due="2026-12-04")
    await room.hear(1, "Docs Rohan likh dega, Friday tak.", {"new": [job]} | NOTHING_ELSE)
    card = room.cards["card-write-the-docs"]
    assert (card.owner, card.due) == (found, date(2026, 12, 4))


@pytest.mark.parametrize("due", ["Friday", "2026-11-27"])
async def test_a_day_that_makes_no_sense_is_left_out(room: "Room", due: str) -> None:
    await room.hear(1, "Docs?", {"new": [room.new("Write the docs", "job", due=due)]} | NOTHING_ELSE)
    assert room.cards["card-write-the-docs"].due is None


async def test_the_board_asks_when_something_sounds_decided(room: "Room") -> None:
    idea = room.new("Send the reports with a cron job", name="cron")
    await room.hear(1, "Cron se bhejein?", {"new": [idea]} | NOTHING_ELSE)
    assert room.questions == ()
    card = "card-send-the-reports-with-a-cron-job"
    await room.hear(2, "Haan, final.", NOTHING_ELSE | {"new": [], "decided": decided(card, "line-2", "line-1")})
    (question,) = room.questions
    assert (question.card, question.lines) == (card, ("line-1", "line-2"))
    assert room.cards[card].kind == "idea", "only a person makes it final"
    assert room.asked()["before"][0]["id"] == "line-1"

    await room.hear(3, "Haan haan.", NOTHING_ELSE | {"new": [], "decided": decided(card, "line-3")})
    assert room.questions == (question,), "it's asked once"
    assert room.asked()["board"][0]["asked"] is True


async def test_what_was_said_to_the_agent_isnt_read(room: "Room") -> None:
    await room.hear(1, f"{brand().agent.name}, reports ke liye kya final hua?")
    assert room.server.asked == []
    await room.hear(2, f"Haan, cron final. {brand().agent.name}, note kar lo, logs Rohan dekhega.")
    assert room.asked()["new"][0]["text"] == "Haan, cron final."
    assert room.asked()["before"][0]["to_agent"] is True


async def test_nothing_is_asked_about_talk_that_has_the_agents_name(room: "Room") -> None:
    text = f"Aaj {brand().agent.name} bahut slow hai, cron final."
    reply = NOTHING_ELSE | {"new": [room.new("Reports by cron", name="r")], "decided": decided("r", "line-1")}
    await room.hear(1, text, reply)
    assert room.questions == ()
    assert room.asked()["new"][0]["to_agent"] is True


async def test_old_lines_alone_settle_nothing(room: "Room") -> None:
    await room.hear(1, "Cron?", {"new": [room.new("Reports by cron")]} | NOTHING_ELSE)
    reply = NOTHING_ELSE | {"new": [], "decided": decided("card-reports-by-cron", "line-1")}
    await room.hear(2, "Achha, aur logs?", reply)
    assert room.questions == ()


async def test_a_card_that_a_person_edited_gets_a_suggestion(room: "Room") -> None:
    await room.hear(1, "Dark mode?", {"new": [room.new("Dark mode")]} | NOTHING_ELSE)
    by_hand = ChangeCard(card="card-dark-mode", changes=CardChanges(text="Dark mode at night"))
    await room.publish(StepRequest(request="edit", actions=(by_hand,)))
    change = room.change("card-dark-mode", ("line-2",), text="A dark theme")
    await room.hear(2, "Poora dark theme.", NOTHING_ELSE | {"new": [], "changes": [change]})
    assert room.cards["card-dark-mode"].text == "Dark mode at night"
    (suggestion,) = room.shown.suggestions
    assert suggestion.lines == ("line-2",)


async def test_changes_and_withdrawals(room: "Room") -> None:
    cards = [room.new("Who pays?", "question", name="q"), room.new("The canteen", "option", name="o", about="q")]
    await room.hear(1, "Paise kaun dega? Canteen?", {"new": cards} | NOTHING_ELSE)
    later = room.change("card-the-canteen", ("line-2",), kind="idea", text="The canteen pays, later")
    drop = {"card": "card-who-pays", "why": "Put off", "lines": ["line-2"]}
    await room.hear(
        2, "Baad ka idea hai.", {"heard": [], "decided": [], "new": [], "changes": [later], "withdraw": [drop]}
    )
    card = room.cards["card-the-canteen"]
    assert (card.kind, card.text, card.parent) == ("idea", "The canteen pays, later", None)
    assert room.cards["card-who-pays"].withdrawn == "Put off"
    assert card.lines == ("line-1", "line-2")


@pytest.mark.parametrize(("owner", "kind"), [(None, "idea"), ("Asha", "job")])
async def test_what_was_settled_is_a_job_only_if_somebody_has_it(room: "Room", owner: str | None, kind: str) -> None:
    job = room.new("Add an index", "job", name="i", owner=owner)
    await room.hear(1, "Index laga do, final.", NOTHING_ELSE | {"new": [job], "decided": decided("i", "line-1")})
    assert room.cards["card-add-an-index"].kind == kind
    assert len(room.questions) == (kind == "idea")


async def test_a_settled_idea_doesnt_become_a_job_that_nobody_has(room: "Room") -> None:
    await room.hear(1, "Index?", {"new": [room.new("Add an index")]} | NOTHING_ELSE)
    change = room.change("card-add-an-index", ("line-2",), kind="job")
    reply = NOTHING_ELSE | {"new": [], "changes": [change], "decided": decided("card-add-an-index", "line-2")}
    await room.hear(2, "Haan, laga do.", reply)
    assert room.cards["card-add-an-index"].kind == "idea"
    assert len(room.questions) == 1


@pytest.mark.parametrize("named", ["card-cron-or-a-queue", "card-that-was-never-made"])
async def test_a_question_that_was_settled_gets_its_answer_as_a_card(room: "Room", named: str) -> None:
    await room.hear(1, "Cron ya queue?", {"new": [room.new("Cron or a queue?", "question")]} | NOTHING_ELSE)
    done = room.change("card-cron-or-a-queue", ("line-2",), done=True)
    reply = NOTHING_ELSE | {"new": [], "changes": [done], "decided": decided(named, "line-2")}
    await room.hear(2, "Cron. Final.", reply)
    (question,) = room.questions
    card = room.cards[question.card]
    assert (card.kind, card.text, card.parent) == (
        "option",
        "The reports are sent by a cron job.",
        "card-cron-or-a-queue",
    )
    assert card.lines == ("line-2",)
    await room.answer("final")
    await room.hear(3, "Haan, cron final.", NOTHING_ELSE | {"new": [], "decided": decided(card.parent, "line-3")})
    assert room.questions == (), "its answer is a decision already"


async def test_what_was_settled_isnt_withdrawn(room: "Room") -> None:
    await room.hear(1, "Cron?", {"new": [room.new("Reports by cron")]} | NOTHING_ELSE)
    card = "card-reports-by-cron"
    drop = {"card": card, "why": "Settled", "lines": ["line-2"]}
    reply = NOTHING_ELSE | {"new": [], "withdraw": [drop], "decided": decided(card, "line-2")}
    await room.hear(2, "Haan, final.", reply)
    assert room.cards[card].withdrawn is None
    assert len(room.questions) == 1


async def test_claude_is_told_which_lines_say_final(room: "Room") -> None:
    for number, text in enumerate(
        ("Theek hai, pakka.", "Finally ho gaya", f"Aaj {brand().agent.name} final nahi hua."), 1
    ):
        await room.hear(number, text)
    assert ["says_final" in room.asked(number)["new"][0] for number in range(3)] == [True, False, False]


@pytest.mark.parametrize(("owner", "kind"), [(None, "idea"), ("Asha", "job")])
async def test_a_job_that_nobody_has_can_be_settled(room: "Room", owner: str | None, kind: str) -> None:
    await room.hear(1, "Index kaun lagayega?", {"new": [room.new("Add an index", "job")]} | NOTHING_ELSE)
    change = room.change("card-add-an-index", ("line-2",), text="Add an index on user_id", owner=owner)
    reply = NOTHING_ELSE | {"new": [], "changes": [change], "decided": decided("card-add-an-index", "line-2")}
    await room.hear(2, "Sahi hai, user_id pe.", reply)
    card = room.cards["card-add-an-index"]
    assert (card.kind, card.text, card.owner) == (kind, "Add an index on user_id", owner)
    assert len(room.questions) == (kind == "idea")


async def test_a_made_up_card_alone_settles_nothing(room: "Room") -> None:
    await room.hear(1, "Cron ya queue?", {"new": [room.new("Cron or a queue?", "question")]} | NOTHING_ELSE)
    await room.hear(2, "Final.", NOTHING_ELSE | {"new": [], "decided": decided("card-that-was-never-made", "line-2")})
    assert room.questions == ()
    assert list(room.cards) == ["card-cron-or-a-queue"]


@pytest.mark.parametrize(
    ("words", "owner", "kind"),
    [
        ("Reports table pe index add kar do.", None, "idea"),
        ("Reports table pe index chahiye, kaun karega?", None, "job"),
        ("Who adds the index?", None, "job"),
        ("Index kisko dena hai?", None, "job"),
        ("Main index add kar deta hoon.", None, "job"),
        ("I'll add the index.", None, "job"),
        ("Tum index add kar do.", None, "job"),
        ("Kabir, index add kar do.", "Kabir", "job"),
    ],
)
async def test_an_order_to_nobody_is_an_idea(room: "Room", words: str, owner: str | None, kind: str) -> None:
    job = room.new("Add an index to the reports table", "job", owner=owner)
    await room.hear(1, words, {"new": [job]} | NOTHING_ELSE)
    card = room.cards["card-add-an-index-to-the-reports-table"]
    assert (card.kind, card.status) == (kind, "open" if kind == "job" else None)


async def test_a_yes_to_an_order_to_nobody_asks_if_its_final(room: "Room") -> None:
    card = "card-add-an-index"
    await room.hear(1, "Index add kar do.", {"new": [room.new("Add an index", "job")]} | NOTHING_ELSE)
    await room.hear(2, "Haan, sahi hai.", NOTHING_ELSE | {"new": [], "decided": decided(card, "line-2")})
    (question,) = room.questions
    assert question.card == card


async def test_an_order_to_nobody_is_a_job_once_somebody_has_it(room: "Room") -> None:
    card = "card-add-an-index"
    await room.hear(1, "Index add kar do.", {"new": [room.new("Add an index", "job")]} | NOTHING_ELSE)
    await room.hear(
        2, "Asha karegi.", NOTHING_ELSE | {"new": [], "changes": [room.change(card, ("line-2",), owner="Asha")]}
    )
    assert (room.cards[card].kind, room.cards[card].owner, room.cards[card].status) == ("job", "Asha", "open")


async def test_a_job_with_a_day_stays_one(room: "Room") -> None:
    job = room.new("Add an index", "job", due="2026-12-04")
    await room.hear(1, "Index Friday tak add ho jaye.", {"new": [job]} | NOTHING_ELSE)
    assert room.cards["card-add-an-index"].kind == "job"


@pytest.mark.parametrize(
    "text",
    [
        "Speaker recalls calling the cron job final, and now wants to change it",
        "speaker-2 says the reports are late",
        "The speaker now wants to change it",
        "Somebody remembers that the queue was slow",
        "Kabir recalls that cron was chosen",
        "The team talked about the reports",
    ],
)
async def test_a_card_never_tells_what_somebody_says(room: "Room", text: str) -> None:
    idea = room.new("Send the reports with a cron job", name="cron")
    tells = room.new(text, "reason", name="r", about="cron", stance="rejects")
    await room.hear(1, "Cron job final bola tha, ab badalna hai.", {"new": [idea, tells]} | NOTHING_ELSE)
    assert list(room.cards) == ["card-send-the-reports-with-a-cron-job"]
    change = room.change("card-send-the-reports-with-a-cron-job", ("line-2",), text=text)
    await room.hear(2, "Haan.", NOTHING_ELSE | {"new": [], "changes": [change]})
    assert room.cards["card-send-the-reports-with-a-cron-job"].text == "Send the reports with a cron job"


@pytest.mark.parametrize(
    "text",
    [
        "Speaker volume is too low on old phones",
        "Students say what they ate in the app",
        "Kabir looks after the reports",
        "The team wants fewer servers",
    ],
)
async def test_a_card_about_the_project_stays(room: "Room", text: str) -> None:
    await room.hear(1, "Toh aisa karte hain.", {"new": [room.new(text)]} | NOTHING_ELSE)
    assert [card.text for card in room.cards.values()] == [text]


async def test_what_an_earlier_meeting_settled_isnt_asked_again(room: "Room") -> None:
    await room.publish(RecordWritten(record=earlier("The reports are sent by a cron job.")))
    again = room.new("Send reports by cron job", name="cron")
    await room.hear(
        1, "Reports cron job se. Final.", {"new": [again]} | NOTHING_ELSE | {"decided": sent_by_cron("cron")}
    )
    assert (room.questions, room.cards) == ((), {})

    other = room.new("Send reports by a queue", name="queue")
    settled = [{"card": "queue", "settles": "The reports are sent by a queue.", "lines": ["line-2"]}]
    other["lines"] = ["line-2"]
    await room.hear(2, "Nahi, queue se. Final.", {"new": [other]} | NOTHING_ELSE | {"decided": settled})
    assert [question.card for question in room.questions] == ["card-send-reports-by-a-queue"]


async def test_what_this_meeting_settled_isnt_asked_again(room: "Room") -> None:
    new = room.new("Send reports by cron job", name="cron")
    await room.hear(1, "Cron job se. Final.", {"new": [new]} | NOTHING_ELSE | {"decided": sent_by_cron("cron")})
    await room.answer("final")
    again = room.new("Reports will be sent by cron job", name="cron", lines=("line-2",))
    reply = {"new": [again]} | NOTHING_ELSE | {"decided": sent_by_cron("cron", "line-2")}
    await room.hear(2, "Haan, cron job se hi. Final.", reply)
    assert (room.questions, list(room.cards)) == ((), ["card-send-reports-by-cron-job"])


def sent_by_cron(card: str, line: str = "line-1") -> list[dict[str, Any]]:
    return [{"card": card, "settles": "Reports will be sent by cron job", "lines": [line]}]


def earlier(choice: str) -> DecisionRecord:
    """A decision of an earlier meeting."""
    shared = SharedDecision(
        id="decision-reports",
        title="Reports",
        choice=choice,
        why="",
        status="final",
        decided_at=BEGAN_AT - timedelta(days=7),
        meeting_id="meeting-before",
    )
    return DecisionRecord(shared=shared, private=PrivateDecision())
