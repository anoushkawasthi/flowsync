"""A stand-in for GitHub's API, so tests run the real client without a token or a network.

    hub = FakeGitHub(main={".buildberry/decisions/a.json": "..."}, files=[...])
    async with hub.github() as github: ...

It keeps the comments it's given, so a second run sees the first one's comment.
"""

import json
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import unquote

import httpx2

from .github import GitHub

API = "https://api.github.test"
REPO = "example/canteen"
MAIN = "1" * 40
HEAD = "2" * 40
BOT = "github-actions[bot]"


@dataclass
class FakeGitHub:
    main: dict[str, str] = field(default_factory=dict)
    """Files on the default branch, by path."""
    head: dict[str, str] = field(default_factory=dict)
    """Files on the pull request's branch, by path. Nothing should ever read them."""
    files: list[dict[str, Any]] = field(default_factory=list)
    title: str = "Faster order updates"
    body: str = ""
    comments: list[dict[str, Any]] = field(default_factory=list)
    login: str | None = None
    """Who the token belongs to. None is an Action's token, which gets 403 from `/user`."""
    down: bool = False
    refuse_writing: bool = False
    asked: list[tuple[str, str]] = field(default_factory=list)

    def github(self) -> GitHub:
        http = httpx2.AsyncClient(transport=httpx2.MockTransport(self._handle))
        return GitHub("made-up-token", api=API, seconds=5, http=http)

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        if self.down:
            raise httpx2.ConnectError("made up", request=request)
        path = unquote(request.url.path)
        ref = request.url.params.get("ref")
        self.asked.append((request.method, f"{path}?ref={ref}" if ref else path))
        pulls = f"/repos/{REPO}/pulls/12"
        comments = f"/repos/{REPO}/issues/12/comments"
        contents = f"/repos/{REPO}/contents/"
        page = int(request.url.params.get("page", "1"))
        match request.method, path:
            case "GET", "/user":
                return httpx2.Response(200, json={"login": self.login}) if self.login else httpx2.Response(403)
            case "GET", p if p == f"/repos/{REPO}":
                return httpx2.Response(200, json={"default_branch": "main"})
            case "GET", p if p == f"/repos/{REPO}/commits/main":
                return httpx2.Response(200, json={"sha": MAIN})
            case "GET", p if p == pulls:
                pull = {"title": self.title, "body": self.body, "head": {"sha": HEAD}, "base": {"sha": MAIN}}
                return httpx2.Response(200, json=pull)
            case "GET", p if p == f"{pulls}/files":
                return httpx2.Response(200, json=self.files if page == 1 else [])
            case "GET", p if p.startswith(contents):
                return self._contents(p.removeprefix(contents), ref, request)
            case "GET", p if p == comments:
                return httpx2.Response(200, json=self.comments if page == 1 else [])
            case "POST", p if p == comments:
                return self._write(request, None)
            case "PATCH", p if p.startswith(f"/repos/{REPO}/issues/comments/"):
                return self._write(request, int(p.rsplit("/", 1)[1]))
        return httpx2.Response(404)

    def _contents(self, path: str, ref: str | None, request: httpx2.Request) -> httpx2.Response:
        tree = {MAIN: self.main, HEAD: self.head}.get(ref or "")
        if tree is None:
            return httpx2.Response(404)
        if path in tree:
            return httpx2.Response(200, text=tree[path])
        inside = [name for name in tree if name.startswith(f"{path}/")]
        if not inside:
            return httpx2.Response(404)
        return httpx2.Response(200, json=[{"name": name.rsplit("/", 1)[1], "type": "file"} for name in inside])

    def _write(self, request: httpx2.Request, comment: int | None) -> httpx2.Response:
        if self.refuse_writing:
            return httpx2.Response(403)
        body = json.loads(request.content)["body"]
        if comment is None:
            number = len(self.comments) + 1
            self.comments.append({"id": number, "body": body, "user": {"login": self.login or BOT}})
            return httpx2.Response(201, json=self.comments[-1])
        for one in self.comments:
            if one["id"] == comment:
                one["body"] = body
                return httpx2.Response(200, json=one)
        return httpx2.Response(404)
