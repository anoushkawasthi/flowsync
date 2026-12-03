import os
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every test has its own counter and traces, a key that isn't one, and no site address."""
    for name in os.environ:
        if name.startswith("BUILDBERRY_") or name in ("GITHUB_TOKEN", "GH_TOKEN", "GITHUB_ACTIONS"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("BUILDBERRY_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("BUILDBERRY_CLAUDE_KEY", "sk-made-up-key")
    monkeypatch.setenv("BUILDBERRY_PRCHECK_GITHUB_API", "https://api.github.test")
