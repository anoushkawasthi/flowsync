"""When somebody calls on the agent's raised hand, its sentence is spoken like any other answer."""

import asyncio
from collections.abc import AsyncIterator

import pytest

from buildberry.contracts.events import Answer, AnswerGiven, Hand, HandDown, HandUp
from buildberry.contracts.inside import AnswerPiece

from .conftest import POSTGRES, Room

SENTENCE = "Sessions ke liye Postgres final hua tha, aur abhi Redis ki baat ho rahi hai."
HAND = Hand(
    id="hand-redis", reason="against_a_decision", record=POSTGRES, card=None, sentence=SENTENCE, lines=("line-4",)
)


@pytest.fixture
async def raised(room: Room) -> AsyncIterator[Room]:
    """Its hand is up, and its sentence is published as the part `hand` does it."""
    downs = room.bus.subscribe(HandDown)

    async def say_it() -> None:
        async for down in downs:
            if down.because == "called_on":
                answer = Answer(
                    id="answer-hand",
                    question=None,
                    hand=down.hand,
                    text=SENTENCE,
                    records=(POSTGRES,),
                    clip=None,
                    voice="off",
                    said="",
                )
                room.bus.publish(AnswerPiece(answer=answer.id, text=answer.text))
                room.bus.publish(AnswerGiven(at=None, answer=answer))

    saying = asyncio.create_task(say_it())
    yield room
    saying.cancel()


async def raise_it(room: Room) -> None:
    room.hear("Sessions Redis mein daal dete hain.", 4, "speaker-2")
    room.bus.publish(HandUp(at=None, hand=HAND))
    await room.until(lambda: room.engine.snapshot().hand == HAND)


async def its_sentence(room: Room) -> str:
    """The play of it, once all of it has reached the page."""
    await room.until(lambda: "answer-hand" in room.speaker.answers.values())
    play = next(play for play, answer in room.speaker.answers.items() if answer == "answer-hand")
    await room.until(lambda: play in room.speaker.whole)
    return play


async def test_its_sentence_is_spoken_and_remembered(raised: Room) -> None:
    await raise_it(raised)
    assert not raised.speaker.plays
    raised.hear("{agent}, bolo", 5)
    play = await its_sentence(raised)
    assert raised.state == "speaking"
    raised.speaker.play(play)
    await raised.until(lambda: raised.state == "listening")
    answer = raised.answers[-1]
    assert (answer.hand, answer.voice, answer.said) == (HAND.id, "finished", SENTENCE)


async def test_its_sentence_can_be_stopped(raised: Room) -> None:
    await raise_it(raised)
    raised.hear("{agent}, bolo", 5)
    play = await its_sentence(raised)
    raised.speaker.play(play, 700)
    raised.hear("{agent}, stop", 8, "speaker-2", settled=False)
    await raised.until(lambda: raised.answers[-1].voice == "cut_off")
    assert play in raised.speaker.stopped
    assert raised.answers[-1].said and raised.answers[-1].said != SENTENCE


async def test_calling_on_it_during_an_answer_stops_only_that_answer(raised: Room) -> None:
    first = await raised.ask()
    await raise_it(raised)
    raised.hear("{agent}, bolo", 5)
    play = await its_sentence(raised)
    assert raised.speaker.stopped == [first]
    raised.speaker.play(play)
    await raised.until(lambda: raised.state == "listening")
    assert [(answer.hand, answer.voice) for answer in raised.answers] == [(None, "cut_off"), (HAND.id, "finished")]
