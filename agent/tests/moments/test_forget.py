"""What's deleted and when, with a pretend clock, and what stays."""

import os
from datetime import timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from starlette.testclient import TestClient

from buildberry.contracts.events import Answer, AnswerGiven, EndMeeting, FinalQuestion, FinalQuestionAsked, StartMeeting
from buildberry.contracts.inside import RecordWritten, StepsProposed
from buildberry.contracts.steps import AddCard, Author
from buildberry.discover import Part
from buildberry.hub.server import make_app
from buildberry.moments import part
from buildberry.moments.clips import clip_file
from buildberry.places import data_folder
from buildberry.sound.saver import sound_file

from .conftest import HUB

if TYPE_CHECKING:
    from .conftest import Program, StartProgram

SECRET = "Yeh baat sirf hamare beech"


async def a_meeting(program: "Program") -> str:
    """A meeting that has ended, with one decision that can be heard."""
    meeting = await program.start()
    program.save_sound(meeting.id, 60_000)
    await program.say(1, 30_000, 35_000, SECRET)
    card = AddCard(card="card-a", kind="idea", text="A")
    await program.publish(StepsProposed(author=Author(kind="agent"), lines=("line-1",), actions=(card,)))
    question = FinalQuestion(id="question-a", card="card-a", text="A?", lines=("line-1",))
    answer = Answer(id="answer-a", question=SECRET, hand=None, text="A", records=(), clip=None, voice="off", said="")
    await program.publish(
        FinalQuestionAsked(at=None, question=question),
        AnswerGiven(at=None, answer=answer),
        RecordWritten(record=program.decided(meeting, "a", 30_000, 35_000)),
        EndMeeting(request=f"end-{meeting.id}"),
    )
    assert program.moment("a").clip == "clip-a"
    return meeting.id


def files_in(folder: Path) -> list[Path]:
    return [path for path in folder.rglob("*") if path.is_file()]


def trace_of(program: "Program", days_ago: int) -> Path:
    path = data_folder("traces") / f"{(program.now - timedelta(days=days_ago)).date()}.jsonl"
    path.write_text("{}\n")
    return path


async def test_sound_goes_after_7_days_and_text_after_30(program: "Program", data: Path) -> None:
    meeting = await a_meeting(program)
    traces = [trace_of(program, 0), trace_of(program, 20)]
    others = [data_folder("recordings") / "meeting-ours.wav", data_folder("sound") / "notes.txt"]
    for other in others:
        other.write_text("ours")
        os.utime(other, (0, 0))
    before = program.engine.meeting(meeting)
    assert before is not None and before.lines and before.answers

    await program.later(days=6.9)
    assert sound_file(meeting).exists()
    await program.later(days=0.2)
    assert not sound_file(meeting).exists()
    assert program.moment("a").clip == "clip-a"
    await program.later(days=22)  # 29.1
    now = program.engine.meeting(meeting)
    assert now is not None and now.model_copy(update={"health": before.health}) == before
    assert [path.exists() for path in traces] == [True, False]
    await program.later(days=2)  # 31.1
    after = program.engine.meeting(meeting)
    assert after is not None
    assert (after.lines, after.answers) == ((), ())
    assert (after.board, after.meeting, after.speakers) == (before.board, before.meeting, before.speakers)
    assert [question.lines for question in after.final_questions] == [()]
    assert [path.exists() for path in traces] == [False, False]
    assert program.moment("a").words == "Haan"
    assert clip_file("clip-a").exists()
    assert all(other.exists() for other in others)
    assert not any(SECRET.encode() in path.read_bytes() for path in files_in(data))


async def test_a_meeting_that_is_on_loses_nothing(program: "Program") -> None:
    first = await a_meeting(program)
    await program.publish(StartMeeting(request="second", mode="table", title="Second", everyone_agreed=True))
    second = program.engine.snapshot().meeting
    assert second is not None and second.id != first
    program.save_sound(second.id, 1000)
    await program.say(2, 100, 900)
    await program.later(days=100)
    assert (sound_file(first).exists(), sound_file(second.id).exists()) == (False, True)
    earlier = program.engine.meeting(first)
    assert earlier is not None and earlier.lines == () and earlier.board.cards
    assert len(program.engine.snapshot().lines) == 1


async def test_a_question_can_be_answered_after_its_lines_are_gone(program: "Program") -> None:
    await a_meeting(program)
    await program.later(days=31)
    page = program.engine.join()
    answer = '{"type": "answer_final", "request": "yes", "by": null, "question": "question-a", "answer": "final"}'
    program.engine.read(page, answer)
    (card,) = program.engine.snapshot().board.cards
    assert card.kind == "decision"


@pytest.mark.parametrize("days", ["0", "-1"])
async def test_without_a_time_nothing_is_deleted(
    start_program: "StartProgram", monkeypatch: pytest.MonkeyPatch, days: str
) -> None:
    monkeypatch.setenv("BUILDBERRY_MOMENTS_KEEP_SOUND_DAYS", days)
    monkeypatch.setenv("BUILDBERRY_MOMENTS_KEEP_TEXT_DAYS", days)
    program = await start_program()
    meeting = await a_meeting(program)
    trace = trace_of(program, 1000)
    await program.later(days=10_000)
    assert sound_file(meeting).exists() and trace.exists()
    assert program.engine.snapshot().lines


async def test_a_clip_that_is_gone_is_not_offered(program: "Program") -> None:
    await a_meeting(program)
    clip_file("clip-a").unlink()
    await program.later(days=1)
    assert program.moment("a").no_clip == "deleted"


async def test_a_page_plays_a_clip_and_deletes_the_voices(start_program: "StartProgram", data: Path) -> None:
    program = await start_program()
    meeting = await a_meeting(program)
    await program.stop()
    app = make_app(HUB, [Part("moments", part.run, part.FEATURES)])
    with TestClient(app, base_url="http://127.0.0.1:8790") as client:
        address = "/api/clips/clip-a"
        whole = client.get(address)
        assert (whole.status_code, whole.headers["content-type"]) == (200, "audio/wav")
        assert (whole.headers["accept-ranges"], whole.headers["cache-control"]) == ("bytes", "no-store")
        some = client.get(address, headers={"range": "bytes=100-199"})
        assert (some.status_code, some.content) == (206, whole.content[100:200])
        assert some.headers["content-range"] == f"bytes 100-199/{len(whole.content)}"
        assert client.get(address, headers={"range": "bytes=99999999-"}).status_code == 416
        assert client.head(address).headers["content-length"] == str(len(whole.content))
        for wrong in ("clip-b", "clip-..%2F..%2Fhub", "hub"):
            assert client.get(f"/api/clips/{wrong}").status_code in (404, 422)

        before: Any = client.get("/api/decisions/decision-a").json()
        assert client.delete("/api/meetings/meeting-none/voices").status_code == 404
        assert client.delete(f"/api/meetings/{meeting}/voices").status_code == 204
        assert not [path for path in files_in(data) if path.suffix == ".wav"]
        assert client.get(address).status_code == 404
        after: Any = client.get("/api/decisions/decision-a").json()
        assert after["private"]["moment"] == before["private"]["moment"] | {
            "clip": None,
            "clip_start": None,
            "no_clip": "deleted",
        }
        assert after["shared"] == before["shared"]
        assert client.get(f"/api/meetings/{meeting}").json()["lines"], "only the voices go"

        with client.websocket_connect("ws://127.0.0.1:8790/api/live") as socket:
            assert socket.receive_json()["features"] == ["clips"]


async def test_the_voices_of_a_meeting_that_is_on_stay(start_program: "StartProgram") -> None:
    program = await start_program()
    meeting = await program.start()
    program.save_sound(meeting.id, 1000)
    await program.stop()
    with TestClient(make_app(HUB), base_url="http://127.0.0.1:8790") as client:
        assert client.delete(f"/api/meetings/{meeting.id}/voices").status_code == 409
    assert sound_file(meeting.id).exists()
