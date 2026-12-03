import asyncio
import os
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx2
import pytest

from buildberry.contracts.events import Meeting
from buildberry.contracts.steps import Author, Step, StepAction
from buildberry.hub.state import State
from buildberry.hub.store import Store
from buildberry.lookups.progress import Progress

REPO = "example/canteen"
TOKEN = "made-up-token"


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in os.environ:
        if name.startswith("BUILDBERRY_") or name in ("GITHUB_TOKEN", "GH_TOKEN"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("BUILDBERRY_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("BUILDBERRY_PRCHECK_GITHUB_API", "https://api.github.test")


@dataclass
class FakeGitHub:
    merged: list[dict[str, Any]] = field(default_factory=list)
    opened: list[dict[str, Any]] = field(default_factory=list)
    commits: list[dict[str, Any]] = field(default_factory=list)
    brought: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    total_merged: int | None = None
    down: bool = False
    refuse: int | None = None
    asked: list[httpx2.URL] = field(default_factory=list)

    def progress(self, repo: str = REPO) -> Progress:
        http = httpx2.AsyncClient(transport=httpx2.MockTransport(self._handle))
        return Progress(repo, TOKEN, http=http)

    async def _handle(self, request: httpx2.Request) -> httpx2.Response:
        url = request.url
        assert url.host == "api.github.test" and request.method == "GET"
        assert request.headers["Authorization"] == f"Bearer {TOKEN}"
        self.asked.append(url)
        await asyncio.sleep(0)
        if self.down:
            raise httpx2.ConnectError(TOKEN, request=request)
        if self.refuse:
            return httpx2.Response(self.refuse, json={"message": TOKEN})
        if url.path == "/search/issues":
            query = url.params["q"]
            assert query.startswith(f"repo:{REPO} is:pr ")
            if " is:merged " in query:
                total = self.total_merged if self.total_merged is not None else len(self.merged)
                return httpx2.Response(200, json={"total_count": total, "items": self.merged})
            assert " is:open" in query
            return httpx2.Response(200, json={"total_count": len(self.opened), "items": self.opened})
        path = f"/repos/{REPO}/commits"
        if url.path == path:
            return httpx2.Response(200, json=self.commits)
        sha, suffix = url.path.removeprefix(f"{path}/").split("/")
        assert suffix == "pulls"
        return httpx2.Response(200, json=self.brought[sha])


def pull(
    number: int,
    login: str,
    title: str,
    *,
    hours: float = 2.5,
    merged: bool = True,
    draft: bool = False,
    account: str = "User",
) -> dict[str, Any]:
    now = datetime.now(UTC)
    at = now - timedelta(hours=hours)
    return {
        "number": number,
        "user": {"login": login, "type": account},
        "title": title,
        "created_at": (now - timedelta(days=8) if merged else at).isoformat(),
        "draft": draft,
        "pull_request": {"merged_at": at.isoformat() if merged else None},
    }


def commit(
    digit: str, login: str | None, name: str, message: str, *, hours: float, account: str = "User"
) -> dict[str, Any]:
    now = datetime.now(UTC)
    return {
        "sha": digit * 40,
        "author": {"login": login, "type": account} if login else None,
        "commit": {
            "author": {"name": name, "date": (now - timedelta(days=14)).isoformat()},
            "committer": {"date": (now - timedelta(hours=hours)).isoformat()},
            "message": message,
        },
    }


def save_meeting(name: str, began: datetime, *actions: StepAction) -> None:
    meeting = Meeting(id=name, title=name, mode="table", people=(), words=(), began_at=began, length=60_000)
    author = Author(kind="agent")
    steps = [
        Step(number=number, at=number * 1000, author=author, action=action) for number, action in enumerate(actions, 1)
    ]
    with closing(Store()) as store, store.in_one_piece():
        store.save(State(), State(meeting=meeting, steps=steps))
