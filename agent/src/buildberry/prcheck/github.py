"""GitHub's REST API, for the little the pull request check needs.

Everything is read through the API. The pull request's code is never checked out, built or run.
"""

from types import TracebackType
from typing import Any, Self
from urllib.parse import quote

import httpx2

RAW = "application/vnd.github.raw+json"
JSON = "application/vnd.github+json"
PAGE = 100
MOST_PAGES = 30  # GitHub lists at most 3,000 files of a pull request


class GitHubError(Exception):
    """GitHub couldn't be reached, or said no. The message says what, in plain words, and never holds the token."""


class GitHub:
    def __init__(self, token: str, *, api: str, seconds: float, http: httpx2.AsyncClient | None = None) -> None:
        """`http` takes the place of the network in tests."""
        headers = {"Accept": JSON, "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "buildberry-pr-check"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._http = http or httpx2.AsyncClient()
        self._api = api.rstrip("/")
        self._headers = headers
        self._seconds = seconds

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        await self._http.aclose()

    async def _call(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str | int] | None = None,
        body: dict[str, Any] | None = None,
        accept: str = JSON,
        missing_ok: bool = False,
    ) -> httpx2.Response | None:
        try:
            response = await self._http.request(
                method,
                f"{self._api}{path}",
                params=params,
                json=body,
                headers={**self._headers, "Accept": accept},
                timeout=self._seconds,
            )
        except httpx2.HTTPError as error:
            raise GitHubError(f"GitHub can't be reached ({type(error).__name__}).") from None
        if response.status_code == 404 and missing_ok:
            return None
        if response.status_code >= 400:
            raise GitHubError(f"GitHub answered {response.status_code} to {method} {path}.")
        return response

    async def _json(self, path: str, **params: str | int) -> Any:
        response = await self._call("GET", path, params=params)
        assert response is not None
        try:
            return response.json()
        except ValueError:
            raise GitHubError(f"GitHub's answer to {path} isn't JSON.") from None

    async def _pages(self, path: str) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        for page in range(1, MOST_PAGES + 1):
            items = await self._json(path, per_page=PAGE, page=page)
            if not isinstance(items, list):
                raise GitHubError(f"GitHub's answer to {path} isn't a list.")
            found += items
            if len(items) < PAGE:
                break
        return found

    async def pull_request(self, repo: str, number: int) -> dict[str, Any]:
        pull: dict[str, Any] = await self._json(f"/repos/{repo}/pulls/{number}")
        return pull

    async def main_commit(self, repo: str) -> str:
        """The newest commit on the repo's default branch."""
        branch = (await self._json(f"/repos/{repo}"))["default_branch"]
        commit: str = (await self._json(f"/repos/{repo}/commits/{quote(branch, safe='')}"))["sha"]
        return commit

    async def files(self, repo: str, number: int) -> list[dict[str, Any]]:
        """The changed files, each with its `patch` when GitHub has one."""
        return await self._pages(f"/repos/{repo}/pulls/{number}/files")

    async def folder(self, repo: str, path: str, commit: str) -> list[dict[str, Any]]:
        """What's in a folder at one commit. Empty if the folder isn't there."""
        response = await self._call(
            "GET", f"/repos/{repo}/contents/{quote(path)}", params={"ref": commit}, missing_ok=True
        )
        if response is None:
            return []
        items = response.json()
        return items if isinstance(items, list) else []

    async def text(self, repo: str, path: str, commit: str) -> str:
        """One file's text at one commit."""
        response = await self._call("GET", f"/repos/{repo}/contents/{quote(path)}", params={"ref": commit}, accept=RAW)
        assert response is not None
        return response.text

    async def comments(self, repo: str, number: int) -> list[dict[str, Any]]:
        """The pull request's comments, oldest first."""
        return await self._pages(f"/repos/{repo}/issues/{number}/comments")

    async def add_comment(self, repo: str, number: int, body: str) -> None:
        await self._call("POST", f"/repos/{repo}/issues/{number}/comments", body={"body": body})

    async def edit_comment(self, repo: str, comment: int, body: str) -> None:
        await self._call("PATCH", f"/repos/{repo}/issues/comments/{comment}", body={"body": body})

    async def login(self) -> str | None:
        """Who the token belongs to, or None for the token of a GitHub Action, which can't ask."""
        if "Authorization" not in self._headers:
            return None
        try:
            response = await self._call("GET", "/user", missing_ok=True)
        except GitHubError:  # an Action's token gets 403 here
            return None
        if response is None:
            return None
        login = response.json().get("login")
        return login if isinstance(login, str) else None
