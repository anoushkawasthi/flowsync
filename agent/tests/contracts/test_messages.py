import json
from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from buildberry.contracts.events import Answer, FromPage, Hand, ToPage
from buildberry.contracts.pr_check import ChangedFile, PullRequestResult
from buildberry.contracts.sound import (
    MICROPHONE_BYTES,
    VOICE_BYTES,
    SoundFromProgram,
    SoundToProgram,
    pack_piece,
    unpack_piece,
)
from buildberry.contracts.steps import Author, CardChanges

FROM_PAGE: TypeAdapter[Any] = TypeAdapter(FromPage)


def test_only_the_named_changes_are_written() -> None:
    changes = CardChanges.model_validate({"owner": None, "due": "2026-12-04"})
    assert json.loads(changes.model_dump_json()) == {"owner": None, "due": "2026-12-04"}
    assert CardChanges.model_validate_json(changes.model_dump_json()).model_fields_set == {"owner", "due"}


@pytest.mark.parametrize("wrong", [{}, {"text": None}, {"text": ""}, {"kind": None}, {"locked": False}])
def test_changes_that_change_nothing_or_empty_what_must_be_there(wrong: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        CardChanges.model_validate(wrong)


def test_the_agent_has_no_persons_name() -> None:
    with pytest.raises(ValidationError):
        Author(kind="mulberry", name="Asha")


START = {"type": "start_meeting", "request": "1", "title": "T", "mode": "table", "everyone_agreed": True}


def test_a_live_meeting_needs_everyone_to_agree() -> None:
    FROM_PAGE.validate_python(START)
    FROM_PAGE.validate_python({**START, "mode": "recording", "recording": "call", "everyone_agreed": False})


@pytest.mark.parametrize(
    "wrong",
    [
        {**START, "everyone_agreed": False},
        {**START, "mode": "meet", "everyone_agreed": False},
        {**START, "mode": "recording"},
        {**START, "recording": "call"},
        {"type": "end_meeting"},
        {"type": "step_request", "request": "1", "actions": []},
        # A page can't say who it is by itself: the program writes the author.
        {"type": "undo", "request": "1", "step": 1, "author": {"kind": "mulberry", "name": None}},
        {"type": "name_speaker", "request": "1", "name": "Asha"},
        {"type": "name_speaker", "request": "1", "name": "Asha", "speaker": "speaker-1", "line": "line-1"},
        {"type": "health", "request": "1"},
    ],
)
def test_what_a_page_may_not_send(wrong: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        FROM_PAGE.validate_python(wrong)


def test_a_hand_is_about_something() -> None:
    hand = {"id": "hand-1", "sentence": "S", "lines": [], "record": None, "card": "card-a"}
    Hand.model_validate({**hand, "reason": "left_open"})
    for wrong in ({"reason": "against_a_decision"}, {"reason": "left_open", "card": None}):
        with pytest.raises(ValidationError):
            Hand.model_validate({**hand, **wrong})


def test_an_answer_can_be_cut_off() -> None:
    answer = Answer(
        id="answer-1",
        question="Why?",
        hand=None,
        text="Because of this. And that.",
        records=(),
        clip=None,
        voice="cut_off",
        said="Because of this.",
    )
    assert answer.said in answer.text
    with pytest.raises(ValidationError):
        Answer.model_validate({**answer.model_dump(), "hand": "hand-1"})


def test_pieces_of_sound() -> None:
    samples = bytes(range(256)) * 2 + bytes(128)
    frame = pack_piece(70_000, samples)
    assert frame[:4] == b"\x70\x11\x01\x00"
    assert unpack_piece(frame, size=MICROPHONE_BYTES) == (70_000, samples)
    assert (len(frame), len(pack_piece(0, bytes(VOICE_BYTES)))) == (644, 964)
    with pytest.raises(ValueError):
        unpack_piece(frame, size=VOICE_BYTES)
    with pytest.raises(ValueError):
        pack_piece(0, samples[:-1])


def test_each_direction_takes_only_its_own_messages() -> None:
    ack = {"type": "sound_ack", "next": 4}
    TypeAdapter[Any](SoundFromProgram).validate_python(ack)
    for other in (SoundToProgram, ToPage, FromPage):
        with pytest.raises(ValidationError):
            TypeAdapter[Any](other).validate_python(ack)


def test_a_verdict_and_its_conflicts_agree() -> None:
    PullRequestResult(verdict="not_sure")
    with pytest.raises(ValidationError):
        PullRequestResult(verdict="conflict")


def test_only_a_renamed_file_has_an_old_path() -> None:
    with pytest.raises(ValidationError):
        ChangedFile(path="b.ts", old_path="a.ts", change="changed", lines=(), complete=True)
