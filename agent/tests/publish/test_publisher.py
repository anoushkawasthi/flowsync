"""The files follow the records, whatever happens on the way."""

import asyncio
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from buildberry.contracts.decision import DecisionRecord, PrivateDecision
from buildberry.contracts.events import StartMeeting
from buildberry.discover import parts
from buildberry.publish import publisher

from .conftest import decided, git, until

if TYPE_CHECKING:
    from .conftest import Program, Project, StartProgram

FOLDER = ".buildberry/decisions"


def changed(record: DecisionRecord, **values: object) -> DecisionRecord:
    return record.model_copy(update={"shared": record.shared.model_copy(update=values)})


def test_the_part_is_found() -> None:
    assert "publish" in [found.name for found in parts()]


async def test_changes_in_a_few_seconds_are_one_commit(program: "Program", project: "Project") -> None:
    await program.write(decided("cron"), decided("rest"))
    await program.write(changed(decided("cron"), why="It's simple."))
    await until(lambda: len(project.commits()) > 1)
    assert project.commits() == ["Save 2 decisions", "Change README.md"]
    assert project.files() == [f"{FOLDER}/decision-cron.json", f"{FOLDER}/decision-rest.json", "README.md"]
    cron = project.decision("cron")
    assert cron == changed(decided("cron"), why="It's simple.").shared.model_dump(mode="json")
    assert project.text("README.md") == "A shop"


async def test_a_replaced_decision(program: "Program", project: "Project") -> None:
    await program.write(decided("redis"))
    await until(lambda: project.status("redis") == "final")
    await program.write(decided("postgres", replaces=("decision-redis",)))
    await program.write(changed(decided("redis"), status="replaced", replaced_by="decision-postgres"))
    await until(lambda: project.status("redis") == "replaced")
    old, new = project.decision("redis"), project.decision("postgres")
    assert old and new
    assert (old["replaced_by"], new["replaces"]) == ("decision-postgres", ["decision-redis"])
    assert project.commits()[:2] == ["Save 2 decisions", "Save decision-redis"]


@pytest.mark.parametrize("status", ["withdrawn", "idea", "needs_another_look"])
async def test_a_decision_that_no_longer_counts_and_then_does(
    program: "Program", project: "Project", status: str
) -> None:
    await program.write(decided("cron"))
    await until(lambda: project.status("cron") == "final")
    await program.write(decided("cron", status=status))
    await until(lambda: project.status("cron") == status)
    await program.write(decided("cron"))
    await until(lambda: project.status("cron") == "final")
    assert project.commits()[:3] == ["Update decision-cron", "Update decision-cron", "Save decision-cron"]


async def test_what_was_undone_at_once_never_gets_there(program: "Program", project: "Project") -> None:
    await program.write(decided("cron"), decided("queue"), decided("rest"))
    await program.write(decided("cron", status="withdrawn"), decided("queue", status="idea"))
    await until(lambda: len(project.commits()) > 1)
    assert project.files() == [f"{FOLDER}/decision-rest.json", "README.md"]


async def test_private_changes_are_no_commit(program: "Program", project: "Project") -> None:
    await program.write(decided("cron"))
    await until(lambda: len(project.commits()) == 2)
    await program.write(decided("cron").model_copy(update={"private": PrivateDecision(owner="Asha")}))
    await program.write(decided("rest"))
    await until(lambda: len(project.commits()) > 2)
    assert project.commits()[0] == "Save decision-rest"


async def test_somebody_else_pushed_in_between(program: "Program", project: "Project") -> None:
    theirs = project.teammate_pushes("src/app.ts", "start()\n")
    await program.write(decided("cron"))
    await until(lambda: project.status("cron"))
    assert project.commits() == ["Save decision-cron", "Change src/app.ts", "Change README.md"]
    assert git(project.address, "rev-parse", "main~1") == theirs
    assert project.text("src/app.ts") == "start()"
    assert program.health and program.health.state == "ok"


async def test_a_file_edited_by_hand_stays_until_its_decision_changes(
    program: "Program", project: "Project", start_program: "StartProgram", data: Path
) -> None:
    await program.write(decided("cron"), decided("rest"))
    await until(lambda: list(data.glob("publish/*/saved.json")))
    project.teammate_pushes(f"{FOLDER}/decision-cron.json", '{"by": "hand"}\n')
    project.teammate_pushes(f"{FOLDER}/decision-rest.json", None)
    await program.stop()
    program = await start_program()
    await program.write(decided("queue"), decided("rest", status="withdrawn"))
    await until(lambda: project.status("queue"))
    assert project.decision("cron") == {"by": "hand"}
    assert project.decision("rest") is None, "what was deleted isn't made again only to say it's withdrawn"
    await program.write(decided("cron", why="It's simple."))
    await until(lambda: project.status("cron") == "final")


async def test_without_a_connection_it_waits(program: "Program", project: "Project") -> None:
    project.teammate_pushes("src/app.ts", "start()\n")  # so it has to read the repo again, too
    project.go_away()
    await program.write(decided("cron"))
    await program.until("down", "1 decision waits here")
    await program.write(decided("rest"))
    await program.until("down", "2 decisions wait here")
    project.come_back()
    await until(lambda: project.status("rest"))
    assert project.commits()[0] == "Save 2 decisions"
    assert (await program.until("ok")).note == ""


async def test_after_a_restart_it_knows_what_is_not_saved(
    program: "Program", project: "Project", start_program: "StartProgram"
) -> None:
    await program.write(decided("cron"), decided("rest"))
    await until(lambda: project.status("rest"))
    project.go_away()
    await program.write(decided("queue"), decided("rest", status="withdrawn"))
    await program.until("down", "2 decisions wait")
    await program.stop()
    program = await start_program()
    await program.until("down", "2 decisions wait")
    project.come_back()
    await until(lambda: project.status("rest") == "withdrawn")
    assert project.commits()[:2] == ["Save 2 decisions", "Save 2 decisions"]
    await program.until("ok")
    await program.stop()

    await (await start_program()).until("ok")
    assert len(project.commits()) == 3, "what's there isn't saved again"


async def test_a_stop_in_the_middle_of_saving(
    program: "Program", project: "Project", start_program: "StartProgram", data: Path
) -> None:
    await program.write(decided("cron"))
    await until(lambda: project.status("cron"))
    await program.stop()
    (clone,) = data.glob("publish/*/clone")  # noqa: ASYNC240
    (clone / "shallow.lock").touch()
    (clone / "refs" / "project" / "newest.lock").touch()
    (clone.parent / "saved.json").write_text("{")
    program = await start_program()
    await program.write(decided("rest"))
    await until(lambda: project.status("rest"))
    assert project.commits()[0] == "Save decision-rest"


async def test_a_branch_that_takes_no_pushes(program: "Program", project: "Project") -> None:
    project.refuse_pushes(True)
    await program.write(decided("cron"))
    await program.until("down", "may push to `main`")
    assert project.status("cron") is None
    project.refuse_pushes(False)
    await until(lambda: project.status("cron"))


async def test_a_repo_where_the_folder_is_a_file(program: "Program", project: "Project") -> None:
    project.teammate_pushes(".buildberry", "ours\n")
    await program.write(decided("cron"))
    await program.until("down", "has to be a folder")
    assert project.text(".buildberry") == "ours"


async def test_a_branch_that_is_not_there(
    project: "Project", start_program: "StartProgram", monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BUILDBERRY_PROJECT_BRANCH", "trunk")
    await (await start_program()).until("down", "no branch `trunk`")


async def test_names_of_this_meeting_and_earlier_ones_stay_out(program: "Program", project: "Project") -> None:
    start = StartMeeting(request="a", mode="table", title="Orders", people=("Asha Verma",), everyone_agreed=True)
    program.bus.publish(start)
    await until(lambda: program.store.meetings())
    meeting = program.store.meetings()[0].id
    await program.write(decided("cron", choice="Asha sends them by cron.", meeting_id=meeting))
    await program.write(decided("rest", choice="REST, as Verma said."))
    await program.write(decided("asha-s-queue"), decided("jobs", depends_on=("decision-asha-s-queue",)))
    await until(lambda: project.status("rest"))
    cron, rest = project.decision("cron"), project.decision("rest")
    assert cron and rest
    assert cron["choice"] == "A teammate sends them by cron."
    assert rest["choice"] == "REST, as a teammate said."
    assert project.files() == [f"{FOLDER}/decision-cron.json", f"{FOLDER}/decision-rest.json", "README.md"]
    health = await program.until("slow", "decision-asha-s-queue, decision-jobs")
    assert "without the name" in health.note
    await program.write(decided("asha-s-queue", status="withdrawn"), decided("jobs"))
    await program.until("ok")
    assert project.status("jobs") == "final"


async def test_nothing_happens_without_a_repo(start_program: "StartProgram", data: Path) -> None:
    program = await start_program()
    health = await program.until("off")
    assert health == publisher.before_start()
    assert "project.toml" in health.note
    await program.write(decided("cron"))
    await asyncio.sleep(0.3)
    assert not (data / "publish").exists()


@pytest.mark.parametrize(
    "address",
    [
        "https://someone:s3cret@github.com/owner/name.git",
        "https://s3cret@github.com/owner/name.git",
        "https://someone:s3/cret@github.com/owner/name.git",
        "https://github.com/owner/name.git?token=s3cret",
        "ssh://git:s3cret@github.com/owner/name.git",
        "git:s3cret@github.com:owner/name.git",
        "http://github.com/s3cret",
        "ext::sh -c s3cret",
        "--upload-pack=s3cret",
        "../s3cret",
    ],
)
async def test_an_address_that_is_refused(
    start_program: "StartProgram",
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    data: Path,
    address: str,
) -> None:
    monkeypatch.setenv("BUILDBERRY_PROJECT_REPO", address)
    health = await (await start_program()).until("down", "no password or token")
    assert health == publisher.before_start()
    assert "s3" not in health.note + caplog.text
    assert not (data / "publish").exists()


@pytest.mark.parametrize(
    "address",
    [
        "https://github.com/owner/name.git",
        "https://github.com/owner/name",
        "git@github.com:owner/name.git",
        "ssh://git@github.com:22/owner/name.git",
    ],
)
def test_an_address_that_is_taken(monkeypatch: pytest.MonkeyPatch, address: str) -> None:
    monkeypatch.setenv("BUILDBERRY_PROJECT_REPO", address)
    assert address in publisher.before_start().note
