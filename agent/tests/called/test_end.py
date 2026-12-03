"""Ending the meeting when the agent is told to, and not when people only talk about the end."""

import asyncio
from typing import TYPE_CHECKING

import pytest

from buildberry.brand import brand
from buildberry.called import agent as agent_module
from buildberry.called.calls import called_settings
from buildberry.called.name import Name, agents_name, ends_the_meeting
from buildberry.contracts.events import AnswerGiven, Ask, EndMeeting, StopSpeaking

if TYPE_CHECKING:
    from .conftest import Room

CLEAR = [
    "{agent}, end the meeting.",
    "{agent} end the meeting",
    "Hey {agent}, please end the meeting now.",
    "{agent}, can you end the meeting?",
    "Okay {agent}, let's end the call here.",
    "{agent}, meeting khatam karo.",
    "{agent}, meeting khatam kar do please.",
    "{agent}, ab yeh meeting end kar do.",
    "{agent}, khatam karo meeting.",
    "{agent}, bas, meeting band kar do.",
    "{agent}, thank you. End the meeting.",
    "End the meeting, {agent}.",
    "Chalo, aaj ke liye itna hi. Meeting khatam karo, {agent}.",
]
ONLY_TALK = [
    "Let's end the meeting by six today.",
    "End the meeting.",
    "Meeting khatam karo yaar, bhookh lagi hai.",
    "{agent}, meeting khatam hone se pehle yaad dilana.",
    "{agent}, meeting kab khatam hogi?",
    "{agent}, should we end the meeting?",
    "{agent}, don't end the meeting.",
    "{agent}, meeting abhi khatam mat karo.",
    "{agent}, paanch minute mein meeting khatam kar dena.",
    "{agent}, at the end of the meeting give us a summary.",
    "{agent}, note karo ki end the meeting button red hoga.",
    "{agent}, end the meeting page ka design final hai.",
    "Jab hum {agent} ko bolte hain end the meeting, tab kya hota hai?",
    "{agent} will end the meeting.",
    "Maine {agent} se bola meeting khatam karo.",
]


def with_name(line: str) -> str:
    return line.replace("{agent}", brand().agent.name)


@pytest.fixture
def name() -> Name:
    return agents_name(called_settings().misheard)


@pytest.mark.parametrize("line", CLEAR)
def test_it_is_told_to_end_the_meeting(name: Name, line: str) -> None:
    said = name.said(with_name(line))
    assert said is not None and said.kind == "end"


@pytest.mark.parametrize("line", ONLY_TALK)
def test_talk_about_the_end_is_no_order(name: Name, line: str) -> None:
    said = name.said(with_name(line))
    assert said is None or said.kind != "end"


def test_a_question_before_it_is_answered_first(name: Name) -> None:
    said = name.said(with_name("{agent}, Postgres kyun liya tha? End the meeting."))
    assert said is not None and said.kind == "question"


async def test_it_says_bye_and_ends_the_meeting(room: "Room") -> None:
    await room.hear("{agent}, meeting khatam karo.", at=20)
    (answer,) = room.answers
    assert "Bye" in answer.text
    assert room.server.asked == []
    assert len(await room.published(EndMeeting)) == 1
    assert not room.store.latest().on


@pytest.mark.parametrize("how", ["next line", "button", "typed"])
async def test_it_can_be_told_without_its_name_in_the_line(room: "Room", how: str) -> None:
    if how == "next line":
        await room.hear("{agent}.", at=20)
        await room.hear("End the meeting.", at=22)
    elif how == "button":
        await room.publish(Ask(request="ask-1", text=None))
        await room.hear("End the meeting.", at=2)
    else:
        await room.publish(Ask(request="ask-1", text="End the meeting"))
    assert len(await room.published(EndMeeting)) == 1


async def test_people_who_talk_about_the_end_go_on(room: "Room") -> None:
    for place, line in enumerate(one for one in ONLY_TALK if "{agent}" not in one):
        await room.hear(line, at=20 + 15 * place)
    assert await room.published(EndMeeting) == []
    assert room.answers == ()


async def test_the_goodbye_is_heard_to_its_end(room: "Room") -> None:
    """With a voice, which says how far it is."""
    room.bus.publish(room.line(f"{room.name}, end the meeting.", at=20))
    await room.rest()
    (answer,) = room.answers
    for voice in ("waiting", "speaking"):
        room.bus.publish(AnswerGiven(at=None, answer=answer.model_copy(update={"voice": voice})))
        await room.rest()
    assert room.agent.busy
    assert await room.published(EndMeeting) == []
    over = answer.model_copy(update={"voice": "finished", "said": answer.text})
    await room.publish(AnswerGiven(at=None, answer=over))
    assert len(await room.published(EndMeeting)) == 1


@pytest.mark.parametrize("by", ["words", "button", "another call"])
async def test_the_meeting_goes_on_if_it_is_stopped_during_the_goodbye(room: "Room", by: str) -> None:
    room.bus.publish(room.line(f"{room.name}, end the meeting.", at=20))
    await room.rest()
    (answer,) = room.answers
    room.bus.publish(AnswerGiven(at=None, answer=answer.model_copy(update={"voice": "speaking"})))
    await room.rest()
    if by == "words":
        room.bus.publish(room.line(f"{room.name}, ruko.", at=22))
    elif by == "button":
        room.bus.publish(StopSpeaking(request="stop-1"))
    else:
        room.bus.publish(room.line(f"{room.name}, sessions Postgres mein kyun rakhe?", at=22))
    await room.rest()
    cut = answer.model_copy(update={"voice": "cut_off", "said": "Theek"})
    await room.publish(AnswerGiven(at=None, answer=cut))
    assert await room.published(EndMeeting) == []
    assert room.store.latest().on


async def test_a_voice_that_never_comes_to_an_end_does_not_keep_the_meeting(
    room: "Room", monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(agent_module, "GOODBYE_SECONDS", 0.05)
    room.bus.publish(room.line(f"{room.name}, end the meeting.", at=20))
    await room.rest()
    (answer,) = room.answers
    room.bus.publish(AnswerGiven(at=None, answer=answer.model_copy(update={"voice": "speaking"})))
    await asyncio.sleep(0.2)
    await room.settle()
    assert len(await room.published(EndMeeting)) == 1


def test_an_order_to_end_it_is_a_sentence_of_its_own() -> None:
    assert ends_the_meeting("End the meeting.") and not ends_the_meeting("End the meeting with a summary.")
