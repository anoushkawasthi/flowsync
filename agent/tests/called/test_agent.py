"""What comes of being called: answers, orders that are carried out once, and silence."""

import asyncio
import json
from typing import TYPE_CHECKING, Any

import pytest

from buildberry.answer.reply import NOT_DECIDED
from buildberry.answer.write import NO_ANSWER
from buildberry.called.orders import ALREADY_FINAL, NOT_CLEAR
from buildberry.claude.pretend import Reply
from buildberry.contracts.events import (
    AgentChanged,
    Ask,
    ConflictQuestion,
    ConflictQuestionAnswered,
    ConflictQuestionAsked,
    EndMeeting,
    FinalQuestion,
    FinalQuestionAsked,
    OlderDecision,
    SoundHealth,
    StartMeeting,
    StopSpeaking,
)
from buildberry.contracts.inside import AnswerPiece, SoundReached
from buildberry.notes.dialogue import BEGAN_AT

if TYPE_CHECKING:
    from .conftest import OpenRoom, Room

REDIS = "{agent}, Redis kyun reject kiya tha?"
POSTGRES = "decision-sessions-in-postgres"


async def test_a_question_is_answered_from_the_record(room: "Room") -> None:
    await room.published(AgentChanged)
    await room.hear(REDIS, at=10)
    (answer,) = room.answers
    assert answer.question == "Redis kyun reject kiya tha?"
    assert answer.text == "Ek extra server chalana padta, isliye. Postgres hi hai."
    assert answer.records == (POSTGRES,)
    assert answer.voice == "off"
    assert room.shown.agent == "listening"


async def test_it_thinks_and_its_words_come_before_the_whole_answer(room: "Room") -> None:
    everything = room.bus.subscribe(AgentChanged, AnswerPiece)
    room.server.replies = [Reply((f"records: {POSTGRES}\nHaan, ", "Postgres hai."), pause=0.01)]
    await room.hear(REDIS, at=10)
    room.bus.close()
    kinds = [message.state if isinstance(message, AgentChanged) else message.text async for message in everything]
    assert kinds == ["thinking", "Haan,", " Postgres hai.", "listening"]
    assert room.answers[0].text == "Haan, Postgres hai."


async def test_a_record_that_doesnt_exist_is_never_spoken_of(room: "Room") -> None:
    room.replies("records: decision-made-up\nKafka final hua tha. Pakka.")
    await room.hear(REDIS, at=10)
    (answer,) = room.answers
    assert (answer.text, answer.records) == (NOT_DECIDED, ())
    assert [piece.text for piece in await room.published(AnswerPiece)] == [NOT_DECIDED]
    assert [one.value for one in room.server.traces[-1].dropped] == ["decision-made-up"]


@pytest.mark.parametrize("reply", [400, Reply(("Haan, Postgres hai.",)), Reply((f"records: {POSTGRES}\n",))])
async def test_it_says_so_when_there_is_no_usable_reply(room: "Room", reply: Any) -> None:
    room.server.replies = [reply]
    await room.hear(REDIS, at=10)
    assert [answer.text for answer in room.answers] == [NO_ANSWER]
    assert room.server.traces[-1].outcome in ("failed", "bad_check")
    assert room.shown.agent == "listening"


async def test_what_isnt_meant_for_it_is_left_alone(room: "Room") -> None:
    room.replies("not for me")
    await room.hear("{agent}, Lily, Maya, koi bhi naam chalega.", at=10)
    await room.silence(until=20)
    assert len(room.server.asked) == 2  # once as a question and once as an order
    assert room.answers == ()
    assert room.shown.agent == "listening"


async def test_a_line_that_comes_again_is_answered_once(room: "Room") -> None:
    await room.hear(REDIS, at=10)
    await room.hear(REDIS, at=10)
    assert len(room.answers) == 1


async def test_lines_that_may_still_change_are_not_answered(room: "Room") -> None:
    await room.publish(room.line(f"{room.name}, Redis kyun?", 10, settled=False))
    assert room.server.asked == []


async def test_the_name_and_the_question_can_be_two_lines(room: "Room") -> None:
    await room.hear("Hey {agent}.", at=10)
    await room.hear("Toh main chai laata hoon.", at=12, speaker="speaker-2")
    await room.hear("Redis kyun reject kiya tha?", at=15)
    assert [answer.question for answer in room.answers] == ["Redis kyun reject kiya tha?"]
    await room.hear("Postgres kyun liya tha?", at=40, speaker="speaker-2")
    await room.hear("{agent}?", at=42, speaker="speaker-2")
    assert [answer.question for answer in room.answers][1:] == ["Postgres kyun liya tha?"]


async def test_one_word_alone_may_seem_to_be_another_voice(room: "Room") -> None:
    await room.hear("Sessions ke liye kya final hua tha?", at=10)
    await room.hear("{agent},", at=12, speaker="speaker-9")
    await room.hear("{agent}?", at=40, speaker="speaker-10")
    await room.hear("Redis kyun reject kiya tha?", at=42)
    questions = ["Sessions ke liye kya final hua tha?", "Redis kyun reject kiya tha?"]
    assert [answer.question for answer in room.answers] == questions
    await room.hear("Aur kitne users tak chalega?", at=45)
    assert room.asked()["asked"]["how"] == "follow_up", "whoever asked can ask again, and not the voice of the name"


async def test_the_name_after_a_question_is_not_waited_for_to_settle(room: "Room") -> None:
    await room.hear("Sessions ke liye kya final hua tha?", at=10)
    await room.publish(room.line(room.name, 12, settled=False))
    assert room.server.asked == []
    await asyncio.sleep(0.05)
    await room.settle()
    assert len(room.answers) == 1
    await room.hear("{agent}?", at=12)
    assert len(room.server.asked) == 1


async def test_a_name_that_goes_on_is_more_than_the_name(room: "Room") -> None:
    await room.hear("Sessions ke liye kya final hua tha?", at=10)
    await room.publish(room.line(room.name, 12, settled=False))
    await room.publish(room.line(f"{room.name} ne likha hoga", 12, settled=False))
    await asyncio.sleep(0.05)
    await room.hear("{agent} ne likha hoga.", at=12)
    assert room.server.asked == []


async def test_the_name_after_asking_again_doesnt_ask_twice(room: "Room") -> None:
    await room.hear(REDIS, at=10)
    await room.hear("Aur kitne users tak chalega?", at=13)
    await room.hear("{agent}?", at=15)
    assert [answer.question for answer in room.answers] == [
        "Redis kyun reject kiya tha?",
        "Aur kitne users tak chalega?",
    ]


async def test_the_name_doesnt_stop_the_answer_to_the_question_before_it(room: "Room") -> None:
    await room.hear(REDIS, at=10)
    await room.hear("Aur kitne users tak chalega?", at=13)
    await room.publish(AgentChanged(at=None, state="speaking"))
    await room.published(StopSpeaking)
    await room.publish(room.line(room.name, 15, settled=False))
    await asyncio.sleep(0.05)
    await room.hear("{agent}?", at=15)
    assert await room.published(StopSpeaking) == []
    assert len(room.server.asked) == 2


@pytest.mark.parametrize("pause", [0, 0.05])
async def test_the_name_makes_sure_that_it_was_meant(room: "Room", pause: float) -> None:
    await room.hear(REDIS, at=10)
    room.server.replies = [
        Reply(("not for me\n",), pause=pause),
        Reply((f"records: {POSTGRES}\n", "Hazaar se kam tak.")),
    ]
    room.bus.publish(room.line("Aur kitne users tak chalega?", 13))
    await (room.rest() if pause else room.settle())
    await room.hear("{agent}?", at=15)
    assert [answer.text for answer in room.answers][1:] == ["Hazaar se kam tak."]


async def test_an_order_waits_while_the_person_still_speaks(room: "Room") -> None:
    room.replies(room.order("note", text="Look after the CI", card_kind="job", owner="Meera"))
    await room.hear("{agent}, note kar lo", at=10)
    await room.publish(room.line("CI pipeline", 12, settled=False))
    await room.silence(until=14)
    assert room.server.asked == []
    await room.hear("CI pipeline Meera dekhegi.", at=12)
    assert room.asked()["asked"]["words"] == "note kar lo CI pipeline Meera dekhegi."


async def test_an_order_that_nobody_goes_on_with(room: "Room") -> None:
    room.replies(room.order("note", text="Take backups"))
    await room.hear("Backups har raat lenge.", at=5)
    await room.hear("{agent}, note kar lo", at=10)
    await room.silence(until=14)
    assert room.asked()["asked"]["words"] == "note kar lo"


async def test_its_name_once_more_doesnt_ask_again(room: "Room") -> None:
    await room.hear(REDIS, at=10)
    await room.hear("{agent}?", at=12)
    await room.silence(until=30)
    assert len(room.server.asked) == 1


async def test_an_order_that_goes_on_after_a_pause(room: "Room") -> None:
    room.replies(room.order("note", text="Look after the CI", card_kind="job", owner="Meera"))
    await room.hear("{agent}, note kar lo", at=10)
    assert room.server.asked == []
    await room.hear("CI Meera dekhegi.", at=12)
    assert room.asked()["asked"]["words"] == "note kar lo CI Meera dekhegi."
    assert room.cards["card-look-after-the-ci"].owner == "Meera"
    assert set(room.cards["card-look-after-the-ci"].lines) == {"line-10", "line-12"}


async def test_the_same_person_can_ask_again_for_ten_seconds(room: "Room") -> None:
    await room.hear(REDIS, at=10)
    await room.hear("Aur kitne users tak chalega?", at=12, speaker="speaker-2")
    await room.hear("Theek hai, samajh gaya.", at=13)
    assert len(room.server.asked) == 1
    await room.hear("Aur kitne users tak chalega?", at=15)
    assert room.asked()["asked"]["how"] == "follow_up"
    assert len(room.answers) == 2
    await room.hear("Aur GraphQL kyun nahi?", at=40)
    assert len(room.server.asked) == 2


async def test_the_ask_button_takes_the_next_line(room: "Room") -> None:
    await room.silence(until=10)
    await room.publish(Ask(request="ask", text=None))
    await room.hear("Redis kyun reject kiya tha?", at=12, speaker=None)
    await room.hear("Aur Vite ka kya?", at=16, speaker=None)
    assert [answer.question for answer in room.answers] == ["Redis kyun reject kiya tha?"]
    assert room.asked()["asked"]["how"] == "button"


async def test_a_typed_question(room: "Room") -> None:
    await room.publish(Ask(request="ask", text="Redis kyun reject kiya tha?"))
    assert [answer.records for answer in room.answers] == [(POSTGRES,)]


async def test_it_waits_until_kept_sound_has_arrived(room: "Room") -> None:
    health = SoundHealth(state="catching_up", level=0, behind=3000, microphone=None)
    room.bus.publish(health)
    room.bus.publish(room.line(f"{room.name}, Redis kyun?", 10))
    await room.rest()
    assert room.server.asked == []
    await room.publish(health.model_copy(update={"state": "connected"}))
    assert len(room.answers) == 1


async def test_it_doesnt_answer_again_after_the_program_was_stopped(open_room: "OpenRoom") -> None:
    room = open_room()
    await room.begin()
    await room.hear(REDIS, at=10)
    await room.stop()
    room = open_room()
    await room.settle()
    await room.hear(REDIS, at=10)
    assert room.server.asked == []
    assert len(room.answers) == 1


async def test_a_new_meeting_drops_what_the_last_one_asked(room: "Room") -> None:
    room.server.replies = [Reply(pause=0.05)]
    room.bus.publish(room.line(f"{room.name}, Redis kyun?", 10))
    await room.rest()
    room.bus.publish(EndMeeting(request="end"))
    await room.publish(StartMeeting(request="start", mode="table", title="Next", everyone_agreed=True))
    assert room.answers == ()


# Orders


async def test_an_order_is_that_persons_step(room: "Room") -> None:
    reply = room.order(
        "note", "Note kar liya.", text="Look after the CI", card_kind="job", owner="meera", due="2026-12-04"
    )
    room.replies(reply)
    await room.hear("{agent}, yeh note kar lo, CI pipeline Meera dekhegi, Friday tak.", at=10)
    card = room.cards["card-look-after-the-ci"]
    assert (card.kind, card.owner, str(card.due), card.lines) == ("job", "Meera", "2026-12-04", ("line-10",))
    assert (card.author.kind, card.author.name) == ("person", "Asha")
    assert [(answer.text, answer.records) for answer in room.answers] == [("Note kar liya.", ())]


def ask_about_dark_mode() -> FinalQuestionAsked:
    question = FinalQuestion(id="question-dark", card="card-dark", text="There's a dark mode.", lines=("line-5",))
    return FinalQuestionAsked(at=None, question=question)


async def test_that_is_final(room: "Room") -> None:
    room.replies(room.order("final", card="card-dark"))
    await room.hear("{agent}, yeh final hai.", at=10)
    assert (room.cards["card-dark"].kind, room.cards["card-dark"].status) == ("decision", "final")
    assert room.steps[-1].author.name == "Asha"


async def test_that_is_final_answers_the_open_question(room: "Room") -> None:
    await room.hear("Dark mode rakhte hain.", at=5)
    await room.publish(ask_about_dark_mode())
    room.replies(room.order("final", card="card-dark"))
    await room.hear("{agent}, yeh final hai.", at=10)
    assert room.shown.final_questions == ()
    assert room.cards["card-dark"].status == "final"
    assert len([step for step in room.steps if step.author.kind == "person"]) == 1


async def test_only_an_idea(room: "Room") -> None:
    await room.hear("Dark mode rakhte hain.", at=5)
    await room.publish(ask_about_dark_mode())
    room.replies(room.order("idea", card="card-dark"))
    await room.hear("{agent}, yeh sirf ek idea hai.", at=10)
    assert room.shown.final_questions == ()
    assert room.cards["card-dark"].kind == "idea"


async def test_what_has_no_card_yet_can_be_final(room: "Room") -> None:
    room.replies(room.order("final", text="Backups run every night."))
    await room.hear("{agent}, yeh final hai.", at=10)
    card = room.cards["card-backups-run-every-night"]
    assert (card.kind, card.status) == ("decision", "final")


REDIS_FINAL = "Login sessions are stored in Redis."


def links(room: "Room") -> list[tuple[str, str, str]]:
    return [(link.kind, link.source, link.target) for link in room.shown.board.links]


async def test_a_new_decision_takes_the_place_of_an_earlier_one(room: "Room") -> None:
    room.replies(room.order("final", "Theek hai, ab Redis final hai.", text=REDIS_FINAL, replaces=[POSTGRES]))
    await room.hear("{agent}, sessions ab Redis mein, Postgres wala replace kar do.", at=10)
    (sent,) = room.asked()["decided"]
    assert (sent["id"], sent["decided"]) == (POSTGRES, f"{BEGAN_AT:%Y-%m-%d}")
    new, old = room.cards["card-login-sessions-are-stored-in-redis"], room.cards["card-sessions-in-postgres"]
    assert (new.kind, new.status) == ("decision", "final")
    assert (old.record, old.status) == (POSTGRES, "replaced")
    assert links(room) == [("replaces", new.id, old.id)]
    assert room.shown.conflict_questions == ()
    assert [answer.text for answer in room.answers] == ["Theek hai, ab Redis final hai."]
    assert {step.author.name for step in room.steps[2:]} == {"Asha"}


async def test_an_idea_on_the_board_takes_the_place_of_an_earlier_decision(room: "Room") -> None:
    await room.hear("Dark mode rakhte hain.", at=5)
    await room.publish(ask_about_dark_mode())
    room.replies(room.order("final", card="card-dark", replaces=[POSTGRES]))
    await room.hear("{agent}, yeh final kar do, purana wala replace.", at=10)
    assert (room.cards["card-dark"].status, room.cards["card-sessions-in-postgres"].status) == ("final", "replaced")


async def test_replacing_answers_the_question_that_the_board_asks(room: "Room") -> None:
    room.replies(room.order("final", card="card-dark"))
    await room.hear("{agent}, yeh final hai.", at=10)
    older = OlderDecision(record=POSTGRES, title="Postgres", decided_at=BEGAN_AT, reason="It can't be both.")
    question = ConflictQuestion(id="question-clash", card="card-dark", against=(older,))
    await room.publish(ConflictQuestionAsked(at=None, question=question))
    assert room.shown.conflict_questions == (question,)
    await room.published(ConflictQuestionAnswered)
    room.replies(room.order("final", card="card-dark", replaces=[POSTGRES]))
    await room.hear("{agent}, purana wala replace kar do.", at=40)
    (answered,) = await room.published(ConflictQuestionAnswered)
    assert (answered.question, answered.answer) == ("question-clash", "replace")
    assert room.cards["card-sessions-in-postgres"].status == "replaced"


async def test_only_a_decision_that_counts_can_be_replaced(room: "Room") -> None:
    room.replies(room.order("final", text=REDIS_FINAL, replaces=["decision-made-up"]))
    await room.hear("{agent}, sessions Redis mein, purana replace kar do.", at=10)
    assert len(room.steps) == 2
    assert [answer.text for answer in room.answers] == [NOT_CLEAR]

    room.replies(room.order("final", text=REDIS_FINAL, replaces=[POSTGRES]))
    await room.hear("{agent}, sessions Redis mein, Postgres wala replace kar do.", at=40)
    room.replies(room.order("final", text="Sessions are stored in memory.", replaces=[POSTGRES]))
    await room.hear("{agent}, sessions memory mein, Postgres wala replace kar do.", at=70)
    assert room.asked()["decided"] == [], "its record follows the board a moment later"
    assert "card-sessions-are-stored-in-memory" not in room.cards


@pytest.mark.parametrize("text", ["Login sessions are kept in Postgres", "Keep login sessions in Postgres, not Redis."])
async def test_what_is_final_already_gets_no_second_decision(room: "Room", text: str) -> None:
    room.replies(room.order("final", "Theek hai, Postgres final hai.", text=text))
    await room.hear("{agent}, sessions Postgres mein, yeh final hai.", at=10)
    assert len(room.steps) == 2
    assert [answer.text for answer in room.answers] == [ALREADY_FINAL]


async def test_a_yes_to_the_offer_to_change_a_decision(room: "Room") -> None:
    offer = "Haan. Redis final kar doon, aur Postgres wala replace?"
    room.replies(f"records: {POSTGRES}\n{offer}")
    await room.hear("{agent}, Postgres wala decision change ho sakta hai?", at=10)
    assert [answer.text for answer in room.answers] == [offer]
    change = room.order("final", "Ho gaya, ab Redis final hai.", text=REDIS_FINAL, replaces=[POSTGRES])
    room.replies("order", change)
    await room.hear("Haan, kar do.", at=16)
    await room.silence(until=30)
    assert room.asked()["answered"][-1]["answer"] == offer
    assert room.cards["card-sessions-in-postgres"].status == "replaced"
    assert room.answers[-1].text == "Ho gaya, ab Redis final hai."


async def test_the_owner_is_x(room: "Room") -> None:
    room.replies(room.order("owner", card="card-docs", owner="Rohan"))
    await room.hear("{agent}, docs ka owner Rohan hai.", at=10)
    assert room.cards["card-docs"].owner == "Rohan"


async def test_undo_that(room: "Room") -> None:
    room.replies(room.order("undo", steps=[2]))
    await room.hear("{agent}, undo that.", at=10)
    assert room.cards["card-docs"].withdrawn is not None
    assert [step["number"] for step in room.asked()["steps"]] == [1, 2]


@pytest.mark.parametrize(
    "order",
    [
        {"kind": "final", "card": "card-made-up"},
        {"kind": "final", "card": "card-docs"},
        {"kind": "owner", "card": "card-docs", "owner": "Nobody Said"},
        {"kind": "undo", "steps": [99]},
        {"kind": "note"},
    ],
)
async def test_an_order_that_names_what_isnt_there_changes_nothing(room: "Room", order: dict[str, Any]) -> None:
    room.replies(room.order(**order))
    await room.hear("{agent}, isko final kar do.", at=10)
    assert len(room.steps) == 2
    assert [answer.text for answer in room.answers] == [NOT_CLEAR]


async def test_what_looks_like_an_order_may_be_a_question_and_the_other_way(room: "Room") -> None:
    nothing = {"meant_for": "question", "orders": [], "say": ""}
    room.replies(nothing, f"records: {POSTGRES}\nHaan, final hai.")
    await room.hear("{agent}, sessions wala final hai na.", at=10)
    assert [answer.text for answer in room.answers] == ["Haan, final hai."]
    room.replies("order", room.order("owner", card="card-docs", owner="Kabir"))
    await room.hear("{agent}, docs Kabir ko de doge kya?", at=40)
    assert room.cards["card-docs"].owner == "Kabir"


async def test_words_that_dont_tell_are_read_as_a_question_and_as_an_order_at_once(room: "Room") -> None:
    owner = json.dumps(room.order("owner", card="card-docs", owner="Kabir"))
    room.replies(Reply(("order",), pause=0.2), Reply((owner,)))
    await room.hear("{agent}, docs Kabir ke paas rahenge.", at=10)
    room.bus.publish(SoundReached(at=20_000))
    async with asyncio.timeout(5):
        while len(room.server.asked) < 2:  # noqa: ASYNC110
            await asyncio.sleep(0.005)
    assert "answer" not in [trace.job for trace in room.server.traces], "its reply isn't there yet"
    await room.settle()
    assert room.cards["card-docs"].owner == "Kabir"
    assert [answer.text for answer in room.answers] == ["Ho gaya."]


# Stopping


async def speaking(room: "Room") -> None:
    await room.hear(REDIS, at=10)
    await room.publish(AgentChanged(at=None, state="speaking"))
    await room.published(StopSpeaking)


@pytest.mark.parametrize("words", ["{agent}, stop", "{agent} ruko", "{agent}, GraphQL"])
async def test_it_stops_before_the_line_has_ended(room: "Room", words: str) -> None:
    await speaking(room)
    await room.publish(room.line(words.replace("{agent}", room.name), 14, "speaker-2", settled=False))
    assert len(await room.published(StopSpeaking)) == 1


@pytest.mark.parametrize("words", ["{agent}", "Ruko"])
async def test_its_name_or_ruko_alone_stops_it_when_nothing_follows(room: "Room", words: str) -> None:
    await speaking(room)
    words = words.replace("{agent}", room.name)
    await room.publish(room.line(words, 14, "speaker-2", settled=False))
    assert await room.published(StopSpeaking) == []
    await asyncio.sleep(0.05)
    assert len(await room.published(StopSpeaking)) == 1


async def test_talk_doesnt_stop_it(room: "Room") -> None:
    await speaking(room)
    for at, words in enumerate(("Haan", "Stop", "Stop the server", "Ruko", "Ruko, humne mana kiya tha na?"), 14):
        await room.publish(room.line(words, 14 if words.startswith("Ruko") else at, "speaker-2", settled=False))
    await room.publish(room.line(room.name, 30, "speaker-2", settled=False))
    await room.publish(room.line(f"{room.name} ne sahi bola", 30, "speaker-2"))
    await asyncio.sleep(0.05)
    assert await room.published(StopSpeaking) == []
    assert len(room.server.asked) == 1


async def test_stop_isnt_a_question(room: "Room") -> None:
    await speaking(room)
    await room.hear("{agent}, ruko, yaad aa gaya.", at=14, speaker="speaker-2")
    assert len(await room.published(StopSpeaking)) == 1
    assert len(room.server.asked) == 1


async def test_a_new_question_stops_it_and_is_answered(room: "Room") -> None:
    await speaking(room)
    room.server.replies = [Reply((f"records: {POSTGRES}\n", "Postgres mein."), pause=0.02)]
    await room.hear("{agent}, sessions kahan rakhenge?", at=14, speaker="speaker-2")
    assert len(await room.published(StopSpeaking)) == 1
    assert len(room.answers) == 2


async def test_somebody_elses_stop_drops_what_it_has_not_answered(room: "Room") -> None:
    await speaking(room)
    room.server.replies = [Reply((f"records: {POSTGRES}\n", "Postgres mein."), pause=0.05)]
    room.bus.publish(room.line(f"{room.name}, sessions kahan rakhenge?", 14, "speaker-2"))
    await room.rest()
    await room.publish(StopSpeaking(request="from-the-page"))
    assert len(room.answers) == 1


async def test_stop_while_it_thinks_drops_the_question(room: "Room") -> None:
    room.server.replies = [Reply(pause=0.05)]
    room.bus.publish(room.line(f"{room.name}, Redis kyun?", 10))
    await room.rest()
    await room.hear("{agent}, rehne do.", at=12)
    assert room.answers == ()
    assert room.shown.agent == "listening"


async def test_the_ten_seconds_start_when_it_has_finished_speaking(room: "Room") -> None:
    await speaking(room)
    await room.silence(until=30)
    await room.publish(AgentChanged(at=None, state="listening"))
    await room.hear("Aur kitne users tak chalega?", at=35)
    assert len(room.answers) == 2
