"""The hub and this part, with a project's repo on this computer in place of one on GitHub."""

import asyncio
import json
import os
import subprocess
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from buildberry.bus import Bus
from buildberry.contracts.decision import DecisionMoment, DecisionRecord, PrivateDecision, SharedDecision
from buildberry.contracts.events import ServiceHealth
from buildberry.contracts.inside import RecordWritten
from buildberry.hub.engine import Engine, HubSettings
from buildberry.hub.store import Store
from buildberry.publish import part, publisher

HUB = HubSettings(port=8790, pages="", last_words_seconds=0.05, busy_load=1000, busy_memory_mb=0)


def git(folder: Path, *arguments: str) -> str:
    return subprocess.run(["git", *arguments], cwd=folder, check=True, capture_output=True, text=True).stdout.strip()


class Project:
    """The team's repo, and a teammate who works on it in a folder of their own."""

    def __init__(self, folder: Path) -> None:
        self.address = folder / "project.git"
        self._teammate = folder / "teammate"
        git(folder, "init", "--quiet", "--bare", "--initial-branch=main", str(self.address))
        git(folder, "clone", "--quiet", str(self.address), str(self._teammate))
        self.teammate_pushes("README.md", "A shop\n")

    def teammate_pushes(self, path: str, text: str | None) -> str:
        """Change one file, or delete it. What comes back is the commit."""
        if self.commits():
            git(self._teammate, "pull", "--quiet", "--ff-only")
        file = self._teammate / path
        if text is None:
            file.unlink()
        else:
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text)
        git(self._teammate, "add", "--all")
        git(self._teammate, "commit", "--quiet", "--message", f"Change {path}")
        git(self._teammate, "push", "--quiet", "origin", "HEAD:main")
        return git(self._teammate, "rev-parse", "HEAD")

    def commits(self) -> list[str]:
        """What each commit says in its first line, the newest first."""
        if not git(self.address, "for-each-ref", "refs/heads/main"):
            return []
        return git(self.address, "log", "--format=%s", "main").splitlines()

    def files(self) -> list[str]:
        return git(self.address, "ls-tree", "-r", "--name-only", "main").splitlines()

    def text(self, path: str) -> str:
        return git(self.address, "show", f"main:{path}")

    def decision(self, name: str) -> dict[str, Any] | None:
        path = f".buildberry/decisions/decision-{name}.json"
        return json.loads(self.text(path)) if path in self.files() else None

    def status(self, name: str) -> str | None:
        decision = self.decision(name)
        return decision and decision.get("status")

    def go_away(self) -> None:
        """As if this computer had no internet."""
        self.address.rename(self.address.with_name("away"))

    def come_back(self) -> None:
        self.address.with_name("away").rename(self.address)

    def refuse_pushes(self, refuse: bool) -> None:
        """As a branch does that only takes pull requests."""
        hook = self.address / "hooks" / "pre-receive"
        hook.write_text(f"#!/bin/sh\nexit {int(refuse)}\n")
        hook.chmod(0o755)


def decided(name: str, words: str = "Haan", **values: Any) -> DecisionRecord:
    shared: dict[str, Any] = {
        "title": name,
        "choice": f"We use {name}.",
        "why": "",
        "status": "final",
        "decided_at": datetime(2026, 12, 2, 15, tzinfo=UTC),
        "meeting_id": None,
    }
    moment = DecisionMoment(words=words, speaker=None, start=0, end=900, clip=None, no_clip="being_cut")
    return DecisionRecord(
        shared=SharedDecision(id=f"decision-{name}", **shared | values), private=PrivateDecision(moment=moment)
    )


class Program:
    def __init__(self) -> None:
        self.bus = Bus()
        self.store = Store()
        self.engine = Engine(self.bus, self.store, HUB)
        self.told = self.bus.subscribe(ServiceHealth)
        self._running = [asyncio.create_task(part.run(self.bus)), asyncio.create_task(self.engine.run())]

    async def stop(self) -> None:
        for task in self._running:
            task.cancel()
        await asyncio.gather(*self._running, return_exceptions=True)
        self.store.close()

    async def write(self, *records: DecisionRecord) -> None:
        """As the notes do it."""
        for record in records:
            self.bus.publish(RecordWritten(record=record))
        await asyncio.sleep(0)

    @property
    def health(self) -> ServiceHealth | None:
        """What the board shows now."""
        return next((one for one in self.engine.health().services if one.name == "publish"), None)

    async def until(self, state: str, note: str = "") -> ServiceHealth:
        await until(lambda: self.health and self.health.state == state and note in self.health.note)
        assert self.health
        return self.health


async def until(right: Callable[[], object]) -> None:
    async with asyncio.timeout(20):
        while not right():  # noqa: ASYNC110, the repo can only be asked again and again
            await asyncio.sleep(0.02)


type StartProgram = Callable[[], Awaitable[Program]]


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Nothing of this computer's own settings, and hardly any waiting."""
    for name in os.environ:
        if name.startswith(("BUILDBERRY_", "GIT_")):
            monkeypatch.delenv(name)
    (tmp_path / "gitconfig").write_text("[user]\nname = Server\nemail = server@example.com\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("BUILDBERRY_DATA", str(tmp_path / "data"))
    monkeypatch.setattr(publisher, "TOGETHER", 0.1)
    monkeypatch.setattr(publisher, "FIRST_PAUSE", 0.1)
    monkeypatch.setattr(publisher, "LONGEST_PAUSE", 0.2)
    return tmp_path / "data"


@pytest.fixture
def project(tmp_path: Path, data: Path, monkeypatch: pytest.MonkeyPatch) -> Project:
    project = Project(tmp_path)
    monkeypatch.setenv("BUILDBERRY_PROJECT_REPO", str(project.address))
    return project


@pytest.fixture
async def start_program() -> AsyncIterator[StartProgram]:
    """Starts the program, always with the same data folder. The one before has to be stopped."""
    started: list[Program] = []

    async def start() -> Program:
        started.append(Program())
        await asyncio.sleep(0)
        return started[-1]

    yield start
    if started:
        await started[-1].stop()


@pytest.fixture
async def program(project: Project, start_program: StartProgram) -> Program:
    """It runs and has reached the repo."""
    program = await start_program()
    await program.until("ok")
    return program
