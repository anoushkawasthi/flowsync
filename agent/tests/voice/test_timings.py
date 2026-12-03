"""`buildberry timings` shows how long people waited."""

from datetime import UTC, datetime

import pytest

from buildberry.commands import timings as command
from buildberry.voice import timings
from buildberry.voice.timings import Timing


def spoken(answer_sound: int, *, typed: bool = False) -> None:
    timings.write(
        Timing(
            at=datetime(2026, 12, 2, 10, tzinfo=UTC),
            answer="answer-1",
            typed=typed,
            understood=800,
            first_words=1800,
            answer_sound=answer_sound,
        )
    )


def test_it_prints_each_answer_and_the_half_and_the_longest(capsys: pytest.CaptureFixture[str]) -> None:
    for time in (2000, 2400, 5000):
        spoken(time)
    spoken(9000, typed=True)
    command.run(last=10)
    lines = capsys.readouterr().out.splitlines()
    assert "3 asked aloud" in lines
    assert next(line for line in lines if line.startswith("half within")).split()[-1] == "2.40"
    assert next(line for line in lines if line.startswith("longest")).split()[-1] == "5.00"


def test_it_says_so_when_there_are_none() -> None:
    with pytest.raises(SystemExit, match="No answer"):
        command.run(last=10)


def test_a_line_with_a_time_that_isnt_kept_any_more() -> None:
    spoken(2000)
    (file,) = timings.folder().iterdir()
    file.write_text(file.read_text().replace('"answer_sound"', '"first_sound":900,"answer_sound"'))
    assert [timing.answer_sound for timing in timings.read()] == [2000]


def test_a_broken_line_is_left_out() -> None:
    spoken(2000)
    next(timings.folder().iterdir()).open("a").write("not a timing\n")
    assert len(list(timings.read())) == 1
