"""The whole meeting through all the parts together, with saved replies and no network."""

import asyncio
import os

import pytest

from buildberry.claude import Claude, Trace
from buildberry.claude.options import ClaudeSettings
from buildberry.contracts.steps import Card
from buildberry.settings import load

from .meeting import RightCard, the_meeting
from .play import Whole, play, replies

RIGHT = the_meeting().answers
DUE = {"Sunday": "2026-12-06", "Monday": "2026-12-07"}


@pytest.fixture(scope="module")
def traces() -> list[Trace]:
    return []


@pytest.fixture(scope="module")
def whole(tmp_path_factory: pytest.TempPathFactory, traces: list[Trace]) -> Whole:
    folder = tmp_path_factory.mktemp("whole")

    async def hold() -> Whole:
        settings = load("claude", ClaudeSettings).model_copy(update={"offline": True})
        async with Claude(settings, replies=replies(), on_trace=traces.append) as claude:
            return await play(claude, folder)

    with pytest.MonkeyPatch.context() as patch:
        for name in os.environ:
            if name.startswith("BUILDBERRY_"):
                patch.delenv(name)
        patch.setenv("BUILDBERRY_DATA", str(folder / "data"))
        return asyncio.run(hold())


def the_card(whole: Whole, right: RightCard) -> Card:
    """The only card of this kind that's about this."""
    (card,) = [
        one
        for one in whole.board.board.cards
        if one.kind == right.kind and not one.withdrawn and any(word in one.text.lower() for word in right.words)
    ]
    return card


def test_every_call_has_its_saved_reply(whole: Whole, traces: list[Trace]) -> None:
    assert {trace.outcome for trace in traces} == {"ok"}
    assert {trace.job for trace in traces} == {"notes", "judge", "record", "answer", "orders", "hand"}


@pytest.mark.parametrize("right", RIGHT.cards, ids=lambda right: right.name)
def test_the_board_has_each_right_card(whole: Whole, right: RightCard) -> None:
    card = the_card(whole, right)
    assert card.owner == right.owner
    assert (str(card.due) if card.due else None) == (DUE[right.due] if right.due else None)
    if right.kind == "question":
        assert card.status == "open"


def test_the_idea_is_about_the_fare(whole: Whole) -> None:
    (idea,) = [right for right in RIGHT.cards if right.kind == "idea"]
    assert "fare" in the_card(whole, idea).text


@pytest.mark.parametrize("right", [one for one in RIGHT.cards if one.kind == "decision"], ids=lambda right: right.name)
def test_each_decision_has_a_record_a_clip_and_a_file(whole: Whole, right: RightCard) -> None:
    card = the_card(whole, right)
    assert card.status == "final"
    assert card.record
    record = whole.records[card.record]
    assert record.shared.why
    assert tuple(one.option for one in record.shared.rejected) == right.rejected
    assert bool(record.shared.conditions) == bool(right.only_while)
    assert record.private.moment
    assert record.private.moment.clip in whole.clips
    assert f".buildberry/decisions/{card.record}.json" in whole.files


def test_nothing_else_was_decided(whole: Whole) -> None:
    final = [one for one in whole.board.board.cards if one.kind == "decision" and not one.withdrawn]
    decisions = [one for one in RIGHT.cards if one.kind == "decision"]
    assert len(final) == len(decisions)
    assert len(whole.records) == len(decisions) + len(the_meeting().earlier)
    assert len(whole.files) == len(whole.records)


def test_each_call_gets_one_right_answer(whole: Whole) -> None:
    """That's also the one with a pause before the name, and the one that only goes on from the last answer."""
    asked = [answer for answer in whole.answers.values() if answer.hand is None]
    assert len(asked) == len(RIGHT.calls)
    for right, answer in zip(RIGHT.calls, asked, strict=True):
        assert any(word.lower() in answer.text.lower() for word in right.says)
        rests_on = [the_card(whole, one).record for one in RIGHT.cards if one.name == right.record]
        assert answer.records == tuple(rests_on or filter(None, [right.record]))


def test_each_conversation_that_begins_is_over_before_the_next(whole: Whole) -> None:
    assert whole.conversations
    assert whole.conversations == ["began", "over"] * (len(whole.conversations) // 2)


def test_only_the_last_answer_is_stopped(whole: Whole) -> None:
    *others, last = whole.answers.values()
    assert {answer.voice for answer in others} == {"finished"}
    assert last.voice == "cut_off"


def test_the_hand_goes_up_once_and_says_why(whole: Whole) -> None:
    (hand,) = whole.hands
    assert hand.record == RIGHT.hand.record
    assert whole.hands_down == ["called_on"]
    (answer,) = [one for one in whole.answers.values() if one.hand]
    assert answer.hand == hand.id
    assert any(word in answer.text for word in RIGHT.hand.says)
