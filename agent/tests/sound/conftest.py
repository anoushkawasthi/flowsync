from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Saved sound goes into a temporary folder."""
    folder = tmp_path / "data"
    monkeypatch.setenv("BUILDBERRY_DATA", str(folder))
    return folder
