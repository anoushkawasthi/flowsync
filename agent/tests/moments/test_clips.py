"""When a clip is cut, where it starts and ends, and what a record says when there's none."""

import wave
from typing import TYPE_CHECKING, Any

import pytest

from buildberry.contracts.events import EndMeeting, Line, Meeting
from buildberry.contracts.inside import ClipCut, RecordSaved, RecordWritten, SoundReached
from buildberry.contracts.steps import Author, CardChanges, ChangeCard, Step
from buildberry.discover import parts
from buildberry.hub.state import State
from buildberry.moments.clips import MomentsSettings, clip_file, span
from buildberry.settings import load
from buildberry.sound.saver import Saver, cut, sound_file

if TYPE_CHECKING:
    from .conftest import Program, StartProgram

SETTINGS = MomentsSettings(shortest_seconds=10, longest_seconds=40, lines_before=2, around_seconds=0.5)


def test_the_part_is_found() -> None:
    assert next(found for found in parts() if found.name == "moments").features == ("clips",)
    assert load("moments", MomentsSettings).keep_sound_days == 7
    assert load("moments", MomentsSettings).keep_text_days == 30


@pytest.mark.parametrize(
    ("lines", "deciding", "settling", "expected"),
    [
        ([(1, 6), (7, 14), (15, 20), (21, 26)], 2, [2], (0.5, 20.5)),  # two lines lead there, if there's that much
        ([(30, 33)], 0, [0], (23.5, 33.5)),  # ten seconds at least, and they come before
        ([(1, 3)], 0, [0], (0, 10)),  # or after, at the start of the meeting
        ([(20, 25), (34, 37)], 1, [1], (27.5, 37.5)),  # what was said before a long silence is about something else
        ([(1, 20), (21, 35), (36, 50)], 2, [2], (20.5, 50.5)),  # 40 seconds at most
        ([(20, 25), (26, 28), (29, 31)], 1, [2], (19.5, 31.5)),  # with the line that settled it
        ([(20, 25), (26, 31), (90, 93)], 1, [2], (19.5, 31.5)),  # unless that's too far away
    ],
)
async def test_where_a_clip_starts_and_ends(
    program: "Program",
    lines: list[tuple[int, int]],
    deciding: int,
    settling: list[int],
    expected: tuple[float, float],
) -> None:
    meeting = await program.start()
    state = a_meeting(meeting, *lines)
    action = ChangeCard(card="card-a", changes=CardChanges(kind="decision", status="final"))
    settled = tuple(f"line-{number}" for number in settling)
    state.steps = [Step(number=1, at=99_000, author=Author(kind="person"), lines=settled, action=action)]
    start, end = lines[deciding]
    record = program.decided(meeting, "a", start * 1000, end * 1000, at=99_000)
    assert record.private.moment is not None
    found = span(record, record.private.moment, state, SETTINGS)
    assert tuple(ms / 1000 for ms in found) == expected


@pytest.mark.parametrize(("before", "after"), [(0, 900), (450, 450), (900, 0)])
async def test_a_very_long_line_is_cut_around_the_words(program: "Program", before: int, after: int) -> None:
    meeting = await program.start()
    words = "Haan, Postgres final."
    state = a_meeting(meeting, (10, 100), text="x" * before + words + "x" * after)
    moment = program.decided(meeting, "a", 10_000, 100_000).private.moment
    assert moment is not None
    moment = moment.model_copy(update={"words": words})
    start, end = span(program.decided(meeting, "a", 10_000, 100_000), moment, state, SETTINGS)
    said = 10_000 + 90_000 * (before + len(words) / 2) / (before + after + len(words))
    assert start + 1000 < said < end - 1000
    assert end - start == 40_000


def a_meeting(meeting: Meeting, *lines: tuple[int, int], text: str = "Haan") -> State:
    state = State(meeting=meeting)
    for number, (start, end) in enumerate(lines):
        line = Line(id=f"line-{number}", speaker=None, text=text, start=start * 1000, end=end * 1000, settled=True)
        state.lines[line.id] = line
    return state


async def test_it_waits_for_the_sound_after_the_words(program: "Program") -> None:
    meeting = await program.start()
    await program.sound(meeting.id, 20_000)
    await program.say(1, 14_000, 20_000)
    await program.decide(meeting, "a", 14_000, 20_000)
    assert program.moment("a").no_clip == "being_cut"
    await program.sound(meeting.id, 21_000)
    assert program.moment("a").clip == "clip-a"
    assert program.moment("a").clip_start == 10_700
    with wave.open(str(clip_file("clip-a"))) as file:
        assert (file.getnchannels(), file.getsampwidth(), file.getframerate()) == (1, 2, 16_000)
        assert file.getnframes() == 10 * 16_000


@pytest.mark.parametrize(
    ("lines", "starts"),
    [
        ([(20, 26), (27, 33), (34, 40)], 19_300),  # two lines before the deciding one
        ([(0, 3), (4, 9), (10, 14)], 0),  # the very start of the meeting
    ],
)
async def test_the_record_says_where_its_clip_starts(
    program: "Program", lines: list[tuple[int, int]], starts: int
) -> None:
    meeting = await program.start()
    for number, (start, end) in enumerate(lines):
        # Each part of the sound is told apart by how loud it is, so the clip shows where it was cut.
        program.save_sound(meeting.id, start * 1000, loud=1)
        program.save_sound(meeting.id, end * 1000, loud=number + 2)
        await program.say(number, start * 1000, end * 1000)
    program.save_sound(meeting.id, 60_000)
    start, end = lines[-1]
    await program.decide(meeting, "a", start * 1000, end * 1000)
    await program.publish(SoundReached(at=60_000))
    assert program.moment("a").clip_start == starts
    assert program.store.records()["decision-a"].private.moment == program.moment("a")
    with wave.open(str(clip_file("clip-a"))) as file:
        samples = file.readframes(file.getnframes())
    assert samples == cut(meeting.id, starts, starts + file.getnframes() // 16)


async def test_the_end_of_the_meeting_is_enough(program: "Program") -> None:
    meeting = await program.start()
    await program.sound(meeting.id, 20_000)
    await program.say(1, 14_000, 20_000)
    await program.decide(meeting, "a", 14_000, 20_000)
    await program.publish(EndMeeting(request="end"))
    assert program.moment("a").clip == "clip-a"
    await program.decide(meeting, "b", 14_000, 20_000)  # settled after the meeting
    assert program.moment("b").clip == "clip-b"


async def test_a_stop_in_between_loses_no_clip(start_program: "StartProgram") -> None:
    before = await start_program()
    meeting = await before.start()
    before.save_sound(meeting.id, 20_000)
    await before.say(1, 14_000, 20_000)
    await before.decide(meeting, "a", 14_000, 20_000)
    await before.stop()
    after = await start_program()
    assert after.moment("a").no_clip == "being_cut", "the meeting is still on"
    await after.sound(meeting.id, 21_000)
    assert after.moment("a").clip == "clip-a"


async def test_why_there_is_no_clip(program: "Program", monkeypatch: pytest.MonkeyPatch) -> None:
    meeting = await program.start()
    await program.say(1, 50_000, 51_000)
    await program.decide(meeting, "never-any-sound", 14_000, 20_000)
    assert program.moment("never-any-sound").no_clip == "no_sound"
    assert program.moment("never-any-sound").clip_start is None

    with Saver(meeting.id) as saver:
        saver.skip(20_000)  # listening was paused
    program.save_sound(meeting.id, 60_000)
    await program.decide(meeting, "paused", 14_000, 20_000)
    assert program.moment("paused").no_clip == "no_sound"

    clip_file("clip-full").with_suffix(".part").mkdir()  # so it can't be written
    await program.decide(meeting, "full", 30_000, 35_000)
    assert program.moment("full").no_clip == "failed"

    await program.publish(EndMeeting(request="end"))
    sound_file(meeting.id).unlink()
    await program.decide(meeting, "too-late", 30_000, 35_000)
    assert program.moment("too-late").no_clip == "deleted"


async def test_what_failed_is_tried_again_at_the_next_start(start_program: "StartProgram") -> None:
    before = await start_program()
    meeting = await before.start()
    before.save_sound(meeting.id, 60_000)
    await before.say(1, 50_000, 51_000)
    in_the_way = clip_file("clip-a").with_suffix(".part")
    in_the_way.mkdir()
    await before.decide(meeting, "a", 30_000, 35_000)
    assert before.moment("a").no_clip == "failed"
    await before.stop()
    in_the_way.rmdir()
    assert (await start_program()).moment("a").clip == "clip-a"


async def cut_one(program: "Program") -> Any:
    meeting = await program.start()
    program.save_sound(meeting.id, 60_000)
    await program.say(1, 50_000, 51_000)
    return program.decided(meeting, "a", 30_000, 35_000)


async def test_a_record_that_does_not_know_its_clip_keeps_it(program: "Program") -> None:
    """The notes write a record again while its clip is being cut."""
    record = await cut_one(program)
    await program.publish(RecordWritten(record=record))
    assert program.moment("a").clip_start == 25_700
    again = record.model_copy(update={"shared": record.shared.model_copy(update={"why": "It's simple."})})
    await program.publish(RecordWritten(record=again))
    saved = program.engine.records()[record.shared.id]
    assert saved.shared.why == "It's simple."
    assert saved.private.moment.clip == "clip-a"
    assert saved.private.moment.clip_start == 25_700
    assert program.store.records()[record.shared.id] == saved


async def test_a_clip_does_not_undo_what_was_just_written(program: "Program") -> None:
    record = await cut_one(program)
    again = record.model_copy(update={"shared": record.shared.model_copy(update={"why": "It's simple."})})
    program.heard.close()
    with program.bus.subscribe(RecordSaved) as saved:
        # All three wait for the hub together, so the clip comes from somebody who hasn't seen the second one.
        clip = ClipCut(decision=record.shared.id, clip="clip-a", no_clip=None)
        await program.publish(RecordWritten(record=record), RecordWritten(record=again), clip)
        last = program.engine.records()[record.shared.id]
        assert (last.shared.why, last.private.moment.clip) == ("It's simple.", "clip-a")
    told = [message.record async for message in saved]
    assert told[-1] == last, "the other parts take over the clip"


async def test_a_clip_of_nothing_is_refused(program: "Program") -> None:
    record = await cut_one(program)
    typed = record.model_copy(update={"private": record.private.model_copy(update={"moment": None})})
    await program.publish(ClipCut(decision="decision-a", clip="clip-a", no_clip=None))
    assert program.engine.records() == {}
    await program.publish(RecordWritten(record=typed), ClipCut(decision="decision-a", clip="clip-a", no_clip=None))
    assert program.engine.records()["decision-a"] == typed
