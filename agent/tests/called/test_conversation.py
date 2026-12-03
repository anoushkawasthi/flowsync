"""A conversation with the agent: when it begins, what belongs to it, and when it's over."""

import asyncio
from typing import TYPE_CHECKING

import pytest

from buildberry.called.conversation import ConversationBegan, ConversationOver
from buildberry.called.orders import NOT_CLEAR
from buildberry.contracts.events import AgentChanged, Ask, Hand, HandUp, StopSpeaking
from buildberry.contracts.inside import AnswerPiece

if TYPE_CHECKING:
    from .conftest import Room

REDIS = "{agent}, Redis kyun reject kiya tha?"
WITHOUT_THE_NAME = "Aur Vercel kyun chuna tha?"
HAND = Hand(
    id="hand-redis",
    reason="against_a_decision",
    record="decision-sessions-in-postgres",
    card=None,
    sentence="Redis pehle mana kiya tha.",
    lines=(),
)


async def parts(room: "Room") -> list[str]:
    """What was published of conversations since the last time."""
    names: dict[type, str] = {ConversationBegan: "began", ConversationOver: "over"}
    return [names[type(one)] for one in await room.published(ConversationBegan | ConversationOver)]  # type: ignore[arg-type]


async def speak_until(room: "Room", at: int) -> None:
    """Let its voice speak the last answer up to this second."""
    await room.publish(AgentChanged(at=None, state="speaking"))
    await room.silence(until=at)
    await room.publish(AgentChanged(at=None, state="listening"))


# Beginning and ending


async def test_two_questions_are_one_conversation(room: "Room") -> None:
    await room.hear(REDIS, at=10)
    await speak_until(room, at=15)
    await room.hear(WITHOUT_THE_NAME, at=20)
    await speak_until(room, at=24)
    await room.hear("{agent}, Postgres kab final hua?", at=30)
    await speak_until(room, at=34)
    assert len(room.answers) == 3
    await room.silence(until=44)
    assert await parts(room) == ["began"]
    await room.silence(until=45)
    await room.silence(until=60)
    assert await parts(room) == ["over"]
    await room.hear(REDIS, at=61)
    assert await parts(room) == ["began"]


async def test_it_begins_while_the_sentence_still_goes_on(room: "Room") -> None:
    words = "{agent}, humne login ke sessions ke liye".replace("{agent}", room.name)
    await room.publish(room.line(words, at=10, settled=False))
    assert await parts(room) == ["began"]
    await room.publish(room.line(f"{words} Redis kyun nahi liya tha?", at=10))
    (answer,) = room.answers
    assert answer.question == "humne login ke sessions ke liye Redis kyun nahi liya tha?"
    assert await parts(room) == []


async def test_its_name_alone_begins_it_once_nothing_follows(room: "Room") -> None:
    await room.publish(room.line(room.name, at=10, settled=False))
    assert await parts(room) == []
    await asyncio.sleep(0.05)
    assert await parts(room) == ["began"]


async def test_talk_about_it_begins_nothing(room: "Room") -> None:
    for words in (room.name, f"{room.name} ne", f"{room.name} ne sahi bola tha"):
        await room.publish(room.line(words, at=10, settled=False))
    await room.hear("{agent} ne sahi bola tha.", at=10)
    await asyncio.sleep(0.05)
    assert await parts(room) == []


async def test_what_only_seemed_to_be_a_call_is_over_with_its_line(room: "Room") -> None:
    await room.publish(room.line(f"{room.name}, jo humne banaya", at=10, settled=False))
    await room.publish(room.line(f"{room.name} jo humne banaya", at=10, settled=False))
    await room.silence(until=12)
    assert await parts(room) == ["began"], "the words may still change back"
    await room.hear("{agent} ka demo, jo humne banaya.", at=10)
    await room.silence(until=13)
    assert await parts(room) == ["over"]


async def test_the_ask_button_begins_it(room: "Room") -> None:
    await room.silence(until=10)
    await room.publish(Ask(request="ask", text=None))
    assert await parts(room) == ["began"]
    await room.hear("Redis kyun reject kiya tha?", at=12)
    await room.silence(until=20)
    assert await parts(room) == []
    await room.silence(until=24)
    assert await parts(room) == ["over"]


async def test_a_typed_question_begins_none(room: "Room") -> None:
    await room.publish(Ask(request="ask", text="Redis kyun reject kiya tha?"))
    await room.silence(until=30)
    assert len(room.answers) == 1
    assert await parts(room) == []


async def test_calling_on_its_hand_begins_it(room: "Room") -> None:
    await room.publish(HandUp(at=None, hand=HAND))
    await room.hear("Haan {agent}, bolo.", at=10)
    assert await parts(room) == ["began"]
    await speak_until(room, at=16)
    await room.silence(until=25)
    assert await parts(room) == []
    await room.silence(until=27)
    assert await parts(room) == ["over"]


async def test_calling_on_its_hand_during_an_answer_stops_only_that_answer(room: "Room") -> None:
    await room.hear(REDIS, at=10)
    await room.publish(HandUp(at=None, hand=HAND), AgentChanged(at=None, state="speaking"))
    await room.hear("{agent}, bolo.", at=14)
    await room.publish(AgentChanged(at=None, state="speaking"))
    await asyncio.sleep(0.05)
    assert len(await room.published(StopSpeaking)) == 1


async def test_it_isnt_over_while_somebody_still_asks(room: "Room") -> None:
    await room.hear(REDIS, at=10)
    await speak_until(room, at=15)
    await room.publish(room.line("Aur Vercel", at=24, settled=False))
    await room.silence(until=27)
    assert await parts(room) == ["began"]
    await room.hear(WITHOUT_THE_NAME, at=24)
    assert len(room.answers) == 2


# Being told to stop


async def stop_it(room: "Room", how: str, at: int) -> None:
    if how == "button":
        await room.publish(StopSpeaking(request="from-the-page"))
    else:
        await room.hear(how, at)


@pytest.mark.parametrize("how", ["{agent}, stop.", "{agent} ruko", "Ruko.", "button"])
async def test_after_a_stop_it_has_to_be_called_again(room: "Room", how: str) -> None:
    await room.hear(REDIS, at=10)
    await room.publish(AgentChanged(at=None, state="speaking"))
    await room.silence(until=14)
    await parts(room)
    await stop_it(room, how, at=15)
    await room.publish(AgentChanged(at=None, state="listening"))
    assert await parts(room) == ["over"]
    await room.hear("Achha Kabir, toh login ke liye hum kaunsa provider lenge?", at=20)
    await room.hear("Vercel kyun chuna tha?", at=23)
    assert len(room.answers) == 1
    assert await parts(room) == []
    await room.hear("{agent}, Vercel kyun chuna tha?", at=26)
    assert len(room.answers) == 2
    assert await parts(room) == ["began"]


@pytest.mark.parametrize("how", ["{agent}, stop.", "button"])
async def test_a_stop_while_its_silent_ends_it_too(room: "Room", how: str) -> None:
    await room.hear(REDIS, at=10)
    await speak_until(room, at=15)
    await stop_it(room, how, at=17)
    await room.hear(WITHOUT_THE_NAME, at=19)
    assert len(room.answers) == 1
    assert await parts(room) == ["began", "over"]


async def test_stop_after_a_pause_behind_its_name(room: "Room") -> None:
    await room.hear(REDIS, at=10)
    await room.publish(AgentChanged(at=None, state="speaking"))
    await room.hear("{agent}.", at=13)
    await room.hear("Stop.", at=15)
    await room.hear(WITHOUT_THE_NAME, at=18)
    assert len(room.answers) == 1
    assert await parts(room) == ["began", "over"]


async def test_an_answer_stopped_while_its_written_opens_nothing(room: "Room") -> None:
    room.server.replies[0].pause = 0.02
    room.bus.publish(room.line(REDIS.replace("{agent}", room.name), at=10))
    pieces = room.bus.subscribe(AnswerPiece)
    await anext(pieces)
    await room.publish(AgentChanged(at=None, state="speaking"), StopSpeaking(request="from-the-page"))
    await room.publish(AgentChanged(at=None, state="listening"))
    assert len(room.answers) == 1, "it's still written to its end, for the board"
    await room.hear(WITHOUT_THE_NAME, at=13)
    assert len(room.answers) == 1
    assert await parts(room) == ["began", "over"]


async def test_stop_when_it_wasnt_called_is_silent(room: "Room") -> None:
    await room.hear("{agent}, stop.", at=10)
    await room.silence(until=30)
    assert await parts(room) == []
    assert room.answers == ()


# Without its name


async def test_a_reply_to_its_own_question_counts(room: "Room") -> None:
    room.replies(room.order("note", say="Kaunsa wala final karna hai, REST ya GraphQL?") | {"orders": []})
    await room.hear("{agent}, yeh final hai.", at=10)
    await speak_until(room, at=14)
    room.replies("order", room.order("final", card="card-dark", say="Theek hai, dark mode final hai."))
    await room.hear("Dark mode wala.", at=15)
    assert [answer.text for answer in room.answers][1:] == ["Theek hai, dark mode final hai."]
    assert room.cards["card-dark"].status == "final"
    asked = room.asked()
    assert asked["asked"]["how"] == "follow_up"
    assert asked["answered"][-1]["answer"], "Claude is shown what it asked"


async def test_somebody_else_can_reply_to_its_question(room: "Room") -> None:
    room.replies("records: none\nKaunsa Redis, login wala ya cache wala?")
    await room.hear(REDIS, at=10)
    await speak_until(room, at=14)
    room.replies("records: decision-sessions-in-postgres\nEk extra server chalana padta.")
    await room.hear("Login wala.", at=15, speaker="speaker-2")
    assert len(room.answers) == 2


async def test_it_asks_to_say_it_again(room: "Room") -> None:
    room.replies(room.order("final", card="card-made-up"))
    await room.hear("{agent}, GraphQL final hai.", at=10)
    assert room.answers[0].text == NOT_CLEAR
    await speak_until(room, at=14)
    room.replies("order", room.order("final", card="card-dark"))
    await room.hear("Dark mode wala.", at=16)
    assert len(room.answers) == 2


async def test_after_a_plain_answer_only_a_question_can_be_for_it(room: "Room") -> None:
    await room.hear(REDIS, at=10)
    await speak_until(room, at=14)
    asked = len(room.server.asked)
    await room.hear("Dark mode wala.", at=15)
    await room.hear("Aur docs Kabir dekhega.", at=17, speaker="speaker-2")
    assert len(room.server.asked) == asked
