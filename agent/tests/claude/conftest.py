import os
from pathlib import Path

import pytest

from buildberry.claude import client
from buildberry.claude.pretend import Server


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Every test has its own counter and traces, a key that isn't one, and no waiting between tries."""
    for name in os.environ:
        if name.startswith("BUILDBERRY_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("BUILDBERRY_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("BUILDBERRY_CLAUDE_KEY", "sk-made-up-key")
    monkeypatch.setattr(client, "FIRST_WAIT", 0.0)
    return tmp_path / "data"


@pytest.fixture
def server() -> Server:
    return Server()
