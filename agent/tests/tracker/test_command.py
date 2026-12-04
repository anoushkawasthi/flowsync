"""`buildberry tracker`, with a made-up `.env`."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
import typer
from typer.testing import CliRunner, Result

from buildberry.commands import tracker as command
from buildberry.tracker import sheet

if TYPE_CHECKING:
    from .conftest import Google

type Run = Callable[..., Result]


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Nothing is set up yet."""
    file = tmp_path / ".env"
    file.write_text("BUILDBERRY_CLAUDE_KEY=sk-made-up\nOTHER=1", encoding="utf-8")
    for module in (sheet, command):
        monkeypatch.setattr(module, "env_file", lambda: file)
    for name in (sheet.ADDRESS, sheet.SECRET):
        monkeypatch.delenv(name)
    return file


@pytest.fixture
def run() -> Run:
    app = typer.Typer()
    app.command()(command.run)
    return lambda *arguments: CliRunner().invoke(app, arguments)


def test_the_steps_and_the_script(env: Path, run: Run) -> None:
    first = run()
    assert first.exit_code == 0
    secret = sheet.from_env(sheet.SECRET)
    assert len(secret) > 40
    assert f"const SECRET = '{secret}';" in first.output
    assert "Google hasn't verified this app" in first.output
    assert "{" not in command.STEPS.format(product="")
    assert run().output == first.output  # it's the same secret
    assert run("--script").output in first.output
    assert env.read_text().splitlines()[:2] == ["BUILDBERRY_CLAUDE_KEY=sk-made-up", "OTHER=1"]
    assert env.stat().st_mode & 0o777 == 0o600


def test_the_manifest_does_not_need_a_secret(env: Path, run: Run) -> None:
    before = env.read_bytes()
    result = run("--manifest")
    assert result.exit_code == 0
    assert json.loads(result.output)["oauthScopes"] == [
        "https://www.googleapis.com/auth/spreadsheets.currentonly",
        "https://www.googleapis.com/auth/drive.file",
        "https://www.googleapis.com/auth/drive.metadata",
    ]
    assert env.read_bytes() == before


def test_a_sheet_that_works(google: "Google", run: Run) -> None:
    google.add_to_list("Product", "Rides")
    (doc,) = google.do("docs")
    google.do("edit_doc", doc["id"], "", "Keep this planning note.")
    (before,) = google.do("docs")
    result = run("--check")
    assert result.exit_code == 0, result.output
    assert "The sheet works." in result.output
    assert "The planning doc works. The test idea was removed." in result.output
    assert "nothing under Team yet" in result.output
    assert google.jobs == []
    (after,) = google.do("docs")
    assert (after["text"], after["revision"]) == (before["text"], before["revision"] + 2)
    assert run("--check").exit_code == 0


def test_checking_an_old_script_still_checks_the_sheet(google: "Google", run: Run) -> None:
    google.do("legacy", 1)
    result = run("--check")
    assert result.exit_code == 0, result.output
    assert "The sheet works." in result.output
    assert result.output.count("follow the upgrade steps") == 1
    assert "The planning doc works." not in result.output
    assert google.jobs == [] and google.do("docs")[0]["text"] == "\n"


def test_checking_the_script_before_this_one_says_there_is_a_newer_one(google: "Google", run: Run) -> None:
    assert "newer script" not in run("--check").output
    google.do("legacy", 2)
    result = run("--check")
    assert result.exit_code == 0, result.output
    assert "The planning doc works." in result.output
    assert "newer script" in result.output and "buildberry tracker --script" in result.output


def test_the_address_is_asked_for_and_kept(google: "Google", env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(sheet.SECRET, "made-up-secret")
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    monkeypatch.setattr("builtins.input", lambda _: f" {google.address} ")
    command.run(check=True)
    assert sheet.from_env(sheet.ADDRESS) == google.address


def test_no_address_and_nobody_to_ask(env: Path, run: Run) -> None:
    result = run("--check")
    assert result.exit_code == 1
    assert f"Write {sheet.ADDRESS}=" in result.output


@pytest.mark.parametrize(
    ("trouble", "said"),
    [("private", "Who has access to Anyone"), ("down", "error 500"), ("lost", "No connection")],
)
def test_google_does_not_answer(google: "Google", run: Run, trouble: str, said: str) -> None:
    google.do("trouble", trouble)
    result = run("--check")
    assert result.exit_code == 1
    assert "It doesn't work yet." in result.output and said in result.output
    assert google.address not in result.output and "made-up-secret" not in result.output


def test_google_never_answers(google: "Google", run: Run, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sheet, "SECONDS", 0.2)
    google.do("trouble", "hangs")
    result = run("--check")
    assert result.exit_code == 1 and "Google took too long to answer" in result.output
    assert google.do("posts") == sheet.TRIES


def test_the_sheet_is_not_set_up(new_google: "Google", run: Run) -> None:
    assert "choose `setup`" in run("--check").output


def test_another_secret(google: "Google", run: Run, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(sheet.SECRET, "another")
    assert "another one than this program's" in run("--check").output
    assert google.jobs == []


def test_a_column_has_another_name(google: "Google", run: Run) -> None:
    google.do("edit", "Jobs", -1, "Task", "Kaam")
    assert "no column Task" in run("--check").output
    google.do("edit", "Jobs", -1, "ID", "Number")
    assert "no column ID on the tab Jobs" in run("--check").output


def test_a_wrong_address(run: Run, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(sheet.ADDRESS, "https://docs.google.com/spreadsheets/d/1/edit")
    assert "ends with /exec" in run("--check").output
