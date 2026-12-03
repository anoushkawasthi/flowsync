"""The made-up meeting of `tests/whole`, from its empty spreadsheet to the printed table, with saved replies."""

import functools
import re
from pathlib import Path

import pytest

from buildberry.claude import Claude, Trace, trace
from buildberry.claude.options import Tokens
from buildberry.commands import label, score
from buildberry.scores import again, folder, halves, runs, sheet
from buildberry.scores.count import Numbers
from buildberry.scores.held import open_store, read_held

from ..whole.play import replies
from .labels import THINGS, fill_in

BY_HAND = Numbers(
    finals=3,
    finals_found=3,
    finals_on_board=3,
    ideas=1,
    ideas_found=0,  # "Split the fare", which the notes took for nothing
    opens=1,
    opens_found=1,
    jobs=3,
    jobs_found=3,
    jobs_on_board=4,
    jobs_nobody_has=1,  # "Ask for the company papers needed for KYC", which was only a reason against Razorpay
    places=1,
    hands=1,
    hands_right=1,
    calls=7,
    calls_answered=7,
    answers=7,
    length=287_000,
)
"""Counted by reading the talk, the board, the hands and the answers."""


@pytest.fixture
def settled(meeting: str) -> str:
    """The meeting with the right labels."""
    sheet.write(fill_in(empty(meeting)), folder.settled(meeting))
    return meeting


def empty(meeting: str) -> sheet.Form:
    store = open_store()
    try:
        return sheet.empty_form(read_held(store, meeting))
    finally:
        store.close()


@pytest.fixture
def offline(monkeypatch: pytest.MonkeyPatch) -> None:
    """Claude answers with the saved replies of this meeting."""
    monkeypatch.setenv("BUILDBERRY_CLAUDE_OFFLINE", "true")
    monkeypatch.setattr(score, "Claude", functools.partial(Claude, replies=replies()))


def row(table: str, name: str) -> list[str]:
    """What the first row with this name says, one text for each column."""
    line = next(line for line in table.splitlines() if line.startswith(f"  {name}  "))
    return re.split(r"\s{2,}", line.strip())[1:]


def test_from_the_empty_spreadsheet_to_the_table(
    meeting: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    label.run("saath")
    assert "to improve with" in capsys.readouterr().out
    copies = []
    for by in ("Zoya", "Kunal"):
        form = fill_in(empty(meeting))
        form.by = by
        if by == "Kunal":
            form.things = form.things[1:]
        copies.append(tmp_path / f"{by}.xlsx")
        sheet.write(form, copies[-1])
    label.run("saath", copies)
    said = capsys.readouterr().out
    assert "They agree on what was said: 7 of 8 (88%)" in said
    assert "Zoya: final since line 4" in said
    with pytest.raises(SystemExit, match="nothing to count"):
        score.run()
    assert "still have a note about what's to settle: 1" in capsys.readouterr().out

    form = sheet.read(folder.settled(meeting))
    form.things, form.to_settle = list(THINGS), {}
    sheet.write(form, tmp_path / "done.xlsx")
    label.run("saath", [tmp_path / "done.xlsx"])
    score.run()
    said = capsys.readouterr().out
    assert "what really happened in the meeting" in said
    assert "This run cost nothing." in said
    assert row(said, "found")[0] == "3 of 3 (100%)"
    assert row(said, "on the board, and nobody has to do it") == ["1 of 4 (25%)", "none", "1 of 4 (25%)"]
    assert row(said, "half of them began within") == ["none", "none", "none"]


def test_the_table_agrees_with_what_was_counted_by_hand(settled: str) -> None:
    score.run()
    (scored,) = runs.read(1).meetings
    assert scored.numbers == BY_HAND


def test_a_replay_with_the_same_replies_counts_the_same(
    settled: str, offline: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(score.typer, "confirm", lambda _: True)
    before = folder.data_folder("hub").joinpath("hub.sqlite3").read_bytes()
    score.run()
    score.run(replay=True, pairs=False)
    assert "costs about $0.2" in capsys.readouterr().out
    held, replayed = runs.read(1), runs.read(2)
    assert (held.way, replayed.way) == ("held", "again")
    assert replayed.meetings[0].numbers == BY_HAND
    assert any(one.startswith("notes/v") for one in replayed.prompts)
    assert folder.data_folder("hub").joinpath("hub.sqlite3").read_bytes() == before
    score.run(compare=(1, 2))
    said = capsys.readouterr().out
    assert "a replay of the talk through the program as it is now" in said
    assert "changed" not in said


def test_nothing_is_played_without_a_yes(settled: str, offline: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(score.typer, "confirm", lambda _: False)
    with pytest.raises(SystemExit, match="Nothing was started"):
        score.run(replay=True)
    assert runs.numbers_of_runs() == []


def test_a_replay_that_gets_no_replies_isnt_counted(
    settled: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """What the agent misses without Claude says nothing about the agent."""
    monkeypatch.setenv("BUILDBERRY_CLAUDE_OFFLINE", "true")
    monkeypatch.setattr(score, "Claude", functools.partial(Claude, replies=type(replies())(tmp_path / "none")))
    monkeypatch.setattr(score.typer, "confirm", lambda _: True)
    with pytest.raises(SystemExit, match="nothing is counted"):
        score.run(replay=True)
    assert runs.numbers_of_runs() == []


def test_a_part_that_breaks_ends_the_replay(settled: str, offline: None, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_: object) -> None:
        raise RuntimeError("broken")

    monkeypatch.setattr(again.follow.Notes, "take", broken)
    monkeypatch.setattr(score.typer, "confirm", lambda _: True)
    with pytest.raises(RuntimeError, match="broken"):
        score.run(replay=True)
    assert runs.numbers_of_runs() == []


def a_trace(**more: object) -> Trace:
    held = {
        "id": "one",
        "at": "2026-12-03T15:01:00+05:30",
        "use": "live",
        "offline": False,
        "job": "notes",
        "attempt": 1,
        "prompt": "notes/v2",
        "prompt_fingerprint": "abcdef123",
        "asked_model": "claude-haiku-5-5",
        "model": "claude-haiku-5-5",
        "stable": "",
        "data": "",
        "output": "{}",
        "outcome": "ok",
        "first_ms": 1,
        "ms": 1,
        "tokens": Tokens(),
        "usd": 0.5,
        "usd_is_exact": True,
        "request": None,
    }
    return Trace.model_validate(held | more)


def test_a_replay_is_expected_to_cost_what_the_meeting_did(meeting: str) -> None:
    settings = folder.scores_settings()
    store = open_store()
    held = read_held(store, meeting)
    store.close()
    assert again.estimate(held, settings) == pytest.approx(len(held.lines) * settings.usd_a_line)
    trace.write(a_trace())
    trace.write(a_trace(job="answer", usd=0.25))
    trace.write(a_trace(use="pull_requests"))
    trace.write(a_trace(at="2026-12-03T18:00:00+05:30"))
    assert again.estimate(held, settings) == 0.75


def test_a_replay_stops_when_it_gets_too_dear() -> None:
    bill = again.Bill(most_usd=0.8, tries=3)
    bill.add(a_trace())
    bill.look()
    bill.add(a_trace())
    with pytest.raises(again.Stopped, match=r"cost \$1\.00"):
        bill.look()


def test_one_failed_try_stops_nothing() -> None:
    bill = again.Bill(most_usd=9, tries=3)
    bill.add(a_trace(outcome="failed", problem="No network."))
    bill.look()
    bill.add(a_trace(outcome="failed", problem="No network.", attempt=3))
    with pytest.raises(again.Stopped, match="No network"):
        bill.look()


# Halves and runs


def test_a_meeting_keeps_its_half_and_the_halves_take_turns(data: Path) -> None:
    names = ["meeting-c", "meeting-a", "meeting-d", "meeting-b"]
    given = {name: halves.half_of(name) for name in names}
    assert list(given.values()) == ["improve", "aside", "improve", "aside"]
    assert {name: halves.half_of(name) for name in reversed(names)} == given


def test_two_runs_are_compared_in_the_meetings_that_both_have(data: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def save(number: int, found: int, *names: str) -> None:
        meetings = [
            runs.ScoredMeeting(
                meeting=name,
                title=name,
                half=halves.half_of(name),
                numbers=Numbers(finals=4, finals_found=found),
                pairs=(),
            )
            for name in names
        ]
        runs.save(runs.Run(number=number, at=a_trace().at, way="held", usd=0, meetings=tuple(meetings)))

    save(1, 2, "meeting-a", "meeting-b")
    save(2, 3, "meeting-a", "meeting-b", "meeting-c")
    score.run(compare=(1, 2))
    said = capsys.readouterr().out
    assert said.count("2 of 4 (50%)  3 of 4 (75%)  <- changed") == 2
    assert "only in this run: meeting-c" in said
    with pytest.raises(SystemExit, match="There are: 1, 2"):
        score.run(compare=(1, 7))


def test_without_a_settled_copy_it_says_how_to_begin(meeting: str) -> None:
    with pytest.raises(SystemExit, match="uv run buildberry label"):
        score.run()
