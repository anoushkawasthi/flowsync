import os
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from buildberry.claude.pretend import Server
from buildberry.contracts.decision import DecisionRecord, SharedDecision
from buildberry.hub.store import Store

BEGAN = datetime(2026, 12, 3, 9, tzinfo=UTC)
LOGIN = "decision-college-login"


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in os.environ:
        if name.startswith("BUILDBERRY_") or name in ("GITHUB_TOKEN", "GH_TOKEN"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("BUILDBERRY_DATA", str(tmp_path))
    monkeypatch.setenv("BUILDBERRY_CLAUDE_KEY", "not-a-key")
    monkeypatch.setenv("BUILDBERRY_PROJECT_REPO", "")


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Server:
    server = Server()
    monkeypatch.setattr("buildberry.desk.Claude", lambda: server.claude(tries=1))
    return server


@pytest.fixture
def records() -> dict[str, DecisionRecord]:
    record = DecisionRecord(
        shared=SharedDecision(
            id=LOGIN,
            title="College accounts for login",
            choice="Use college accounts to sign in.",
            why="Students don't need another password.",
            status="final",
            decided_at=BEGAN,
            meeting_id=None,
        )
    )
    with closing(Store()) as store, store.in_one_piece():
        store.save_record(record)
    return {LOGIN: record}
