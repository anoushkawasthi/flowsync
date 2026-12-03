"""The made-up meeting of `tests/whole`, held once. Each test gets a data folder of its own with everything it saved."""

import asyncio
import os
import shutil
from pathlib import Path

import pytest

from buildberry.called import agent as called
from buildberry.claude import Claude
from buildberry.claude.options import ClaudeSettings
from buildberry.contracts.events import SoundHealth
from buildberry.hand import watch
from buildberry.settings import load

from ..whole.play import play, replies

MEETING = "meeting-2026-12-03-saath-chalo"


@pytest.fixture(scope="session")
def held_once(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("held")

    async def hold() -> None:
        settings = load("claude", ClaudeSettings).model_copy(update={"offline": True})
        async with Claude(settings, replies=replies()) as claude:
            await play(claude, folder)

    with pytest.MonkeyPatch.context() as patch:
        for name in os.environ:
            if name.startswith("BUILDBERRY_"):
                patch.delenv(name)
        patch.setenv("BUILDBERRY_DATA", str(folder / "data"))
        # The microphone runs in real time there. On a busy machine it seems to be lost for a moment. The agent would
        # wait until it's back, and the meeting, which brings that news, would wait for the agent. No hand would go up
        # in the meantime either.
        for part in (called, watch):
            patch.setattr(part, "TAKEN", tuple(kind for kind in part.TAKEN if kind is not SoundHealth))
        asyncio.run(hold())
    shutil.copytree(folder / "hands", folder / "data" / "hands", dirs_exist_ok=True)
    return folder / "data"


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty data folder, and no settings from this machine."""
    for name in os.environ:
        if name.startswith("BUILDBERRY_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("BUILDBERRY_DATA", str(tmp_path / "data"))
    return tmp_path / "data"


@pytest.fixture
def meeting(held_once: Path, data: Path) -> str:
    """The meeting's ID. What was saved of it is in the data folder."""
    shutil.copytree(held_once, data)
    return MEETING
