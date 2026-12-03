"""Hi and bye. No reply of Claude is needed for them."""

from typing import TYPE_CHECKING

import pytest

from buildberry.contracts.inside import AnswerPiece

if TYPE_CHECKING:
    from .conftest import Room


@pytest.mark.parametrize(
    "words", ["Hi {agent}.", "Hi, {agent}.", "Hello {agent}!", "{agent}, hi.", "Good morning, {agent}."]
)
async def test_a_greeting_gets_one_back_at_once(room: "Room", words: str) -> None:
    await room.hear(words, at=10)
    (answer,) = room.answers
    assert "Asha" in answer.text and answer.records == ()
    assert answer.text.split()[0].strip(",").lower() in words.lower(), "it greets with the same word"
    assert [piece.text for piece in await room.published(AnswerPiece)] == [answer.text]
    assert room.server.asked == [], "it doesn't wait for Claude"


async def test_two_greetings_get_two_different_ones(room: "Room") -> None:
    await room.hear("Hi {agent}.", at=10)
    await room.hear("Hi {agent}.", at=14)
    first, second = room.answers
    assert first.text != second.text


async def test_a_voice_without_a_name_is_greeted_too(room: "Room") -> None:
    await room.hear("Hi {agent}.", at=10, speaker="speaker-9")
    assert room.answers[0].text.startswith("Hi!")


async def test_hey_only_calls_it(room: "Room") -> None:
    await room.hear("Hey {agent}.", at=10)
    assert room.answers == () and room.server.asked == []


async def test_after_a_greeting_the_question_needs_no_name(room: "Room") -> None:
    await room.hear("Hi {agent}.", at=10)
    await room.hear("Redis kyun reject kiya tha?", at=13)
    _, answer = room.answers
    assert answer.question == "Redis kyun reject kiya tha?" and answer.records
    assert room.asked()["asked"]["how"] == "name"


async def test_a_greeting_with_a_question_is_the_question(room: "Room") -> None:
    await room.hear("Hi {agent}, Redis kyun reject kiya tha?", at=10)
    (answer,) = room.answers
    assert answer.question == "Redis kyun reject kiya tha?"


async def test_talk_after_a_greeting_stays_talk(room: "Room") -> None:
    await room.hear("Hi {agent}.", at=10)
    await room.hear("Chalo login screen dekhte hain.", at=13)
    assert len(room.answers) == 1 and room.server.asked == []


async def test_a_greeting_to_somebody_else_is_not_for_it(room: "Room") -> None:
    for at, words in enumerate(("Hi Kabir.", "Hello everyone.", "Maine {agent} ko hi bola.", "Bye Kabir."), start=10):
        await room.hear(words, at=at)
    assert room.answers == ()


@pytest.mark.parametrize("words", ["{agent}, bye.", "Bye {agent}!", "{agent}, by-by.", "Okay {agent}, thanks, bye."])
async def test_a_bye_gets_one_back_and_is_the_end(room: "Room", words: str) -> None:
    await room.hear(words, at=10)
    await room.hear("Kal kitne baje milna hai?", at=13)
    (answer,) = room.answers
    assert answer.text == "Bye, Asha!"
    assert room.server.asked == []
