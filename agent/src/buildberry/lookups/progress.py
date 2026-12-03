import asyncio
import re
from datetime import UTC, datetime, timedelta
from time import monotonic
from types import TracebackType
from typing import Any, Self
from urllib.parse import urlsplit

import httpx2
from pydantic import BaseModel, ConfigDict, Field

from ..prcheck.github import GitHub, GitHubError
from ..prcheck.options import settings as prcheck_settings
from ..publish.repo import ProjectSettings
from ..settings import load
from .options import settings
from .words import Section, ago, plain, quoted, write

_REPO = re.compile(r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9_.-]{1,100}")
_SSH = re.compile(r"([\w.-]+@[\w.-]+):(.+)")
_PULL_NUMBER = re.compile(r"\(#(\d+)\)$|^Merge pull request #(\d+) ")
_COMMIT_PAGE = 100
_MOST_CHECKED = 5

type _Object = dict[str, Any]


class ProgressAsked(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    days: int = Field(default=7, ge=1, le=30, description="Days of merges and commits to look back, from 1 to 30.")


def repo_name(text: str, web: str) -> str | None:
    repo = text.strip().removesuffix(".git")
    if not _REPO.fullmatch(repo):
        if ssh := _SSH.fullmatch(repo):
            repo = f"ssh://{ssh[1]}/{ssh[2]}"
        try:
            url = urlsplit(repo)
            host = urlsplit(web).hostname
        except ValueError:
            return None
        if (
            url.scheme not in {"https", "ssh"}
            or not host
            or url.hostname != host
            or url.query
            or url.fragment
            or url.password is not None
            or (url.scheme == "https" and url.username is not None)
        ):
            return None
        repo = url.path.strip("/").removesuffix(".git")
    if _REPO.fullmatch(repo) and repo.partition("/")[2] not in {".", ".."}:
        return repo
    return None


def project_repo() -> str:
    return load("project", ProjectSettings).repo


class _Reader(GitHub):
    def __init__(self, token: str, *, api: str, seconds: float, http: httpx2.AsyncClient | None) -> None:
        super().__init__(token, api=api, seconds=seconds, http=http)
        self._headers["User-Agent"] = "buildberry-lookups"

    async def found(self, query: str, sort: str, read: int) -> tuple[int, list[_Object]]:
        answer = await self._json("/search/issues", q=query, sort=sort, order="desc", per_page=read)
        if not isinstance(answer, dict) or not isinstance(answer.get("total_count"), int):
            raise GitHubError("GitHub returned unexpected search results.")
        if answer.get("incomplete_results"):
            raise GitHubError("GitHub's search results are incomplete.")
        items = self._items(answer.get("items"))
        total: int = answer["total_count"]
        return total, items

    async def commits(self, repo: str, since: str) -> list[_Object]:
        return self._items(await self._json(f"/repos/{repo}/commits", since=since, per_page=_COMMIT_PAGE))

    async def pulls_of(self, repo: str, sha: str) -> list[_Object]:
        if not re.fullmatch(r"[0-9a-fA-F]{40}", sha):
            raise GitHubError("GitHub returned an invalid commit ID.")
        return self._items(await self._json(f"/repos/{repo}/commits/{sha}/pulls"))

    @staticmethod
    def _items(items: object) -> list[_Object]:
        if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
            raise GitHubError("GitHub returned an unexpected list.")
        return items


class Progress:
    def __init__(self, repo: str, token: str = "", *, http: httpx2.AsyncClient | None = None) -> None:
        self._options = settings()
        github = prcheck_settings()
        self._repo = repo_name(repo, github.github_web)
        self._no_repo = (
            "Use a GitHub repo such as owner/name or its clone address."
            if repo.strip()
            else "No GitHub repo is set. Use --repo or set repo in agent/settings/project.toml."
        )
        self._github = _Reader(token, api=github.github_api, seconds=self._options.seconds, http=http)
        self._kept: dict[int, tuple[float, str]] = {}
        self._asking: dict[int, asyncio.Task[str]] = {}

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        if asking := tuple(self._asking.values()):
            for task in asking:
                task.cancel()
            await asyncio.gather(*asking, return_exceptions=True)
        await self._github.__aexit__(kind, error, trace)

    async def run(self, asked: ProgressAsked) -> str:
        repo, days = self._repo, asked.days
        if repo is None:
            return self._no_repo
        kept = self._kept.get(days)
        if kept and monotonic() - kept[0] < self._options.keep_seconds:
            return kept[1]
        asking = self._asking.get(days)
        if asking is None:
            asking = self._asking[days] = asyncio.create_task(self._ask(repo, days))
            asking.add_done_callback(lambda _: self._asking.pop(days, None))
        return await asyncio.shield(asking)

    async def _ask(self, repo: str, days: int) -> str:
        unavailable = f"The progress of {repo} can't be looked up right now."
        try:
            async with asyncio.timeout(self._options.seconds):
                text = await self._read(repo, days)
        except GitHubError as error:
            return f"{unavailable} {error}"
        except TimeoutError:
            return f"{unavailable} GitHub didn't answer within {self._options.seconds:g} seconds."
        except (KeyError, TypeError, ValueError, AttributeError):
            return f"{unavailable} GitHub returned unexpected progress data."
        self._kept[days] = (monotonic(), text)
        return text

    async def _read(self, repo: str, days: int) -> str:
        now = datetime.now(UTC)
        since = (now - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        query = f"repo:{repo} is:pr"
        try:
            async with asyncio.TaskGroup() as group:
                merged = group.create_task(self._github.found(f"{query} is:merged merged:>={since}", "updated", 100))
                opened = group.create_task(self._github.found(f"{query} is:open", "created", 30))
                commits = group.create_task(self._github.commits(repo, since))
                merged_total, merges = await merged
                batch = await commits
                numbers = {pull["number"] for pull in merges}
                candidates = []
                bots = 0
                for commit in sorted(batch, key=_committed_at, reverse=True):
                    if _bot(commit["author"], commit["commit"]["author"]["name"] or ""):
                        bots += 1
                        continue
                    named = _PULL_NUMBER.search(_subject(commit))
                    if named and int(named[1] or named[2]) in numbers:
                        continue
                    candidates.append(commit)
                checked = [
                    (commit, group.create_task(self._github.pulls_of(repo, commit["sha"])))
                    for commit in candidates[:_MOST_CHECKED]
                ]
        except* GitHubError as failed:
            raise GitHubError(str(failed.exceptions[0])) from None
        except* (KeyError, TypeError, ValueError, AttributeError):
            raise GitHubError("GitHub returned unexpected progress data.") from None

        open_total, opens = opened.result()
        direct = [commit for commit, pulls in checked if not any(pull["merged_at"] for pull in pulls.result())]
        head = f"Commits without a pull request: {len(direct) or 'none'}."
        if bots:
            head += f" Bot commits not listed: {bots}."
        if unchecked := len(candidates) - len(checked):
            head += f" Older commits not checked for pull requests: {unchecked}."
        if len(batch) == _COMMIT_PAGE:
            head += f" Only the newest {_COMMIT_PAGE} commits were read."
        return write(
            f"Progress of {repo} on GitHub in the last {days} {'day' if days == 1 else 'days'}.",
            (
                _pulls(merges, merged_total, now, merged=True),
                _pulls(opens, open_total, now, merged=False),
                Section(head, tuple(_commit_line(commit, now) for commit in direct)),
            ),
        )


def _bot(account: _Object | None, name: str = "") -> bool:
    account = account or {}
    return (
        account.get("type") == "Bot"
        or (account.get("login") or "").casefold().endswith("[bot]")
        or name.casefold().endswith("[bot]")
    )


def _pulls(pulls: list[_Object], total: int, now: datetime, *, merged: bool) -> Section:
    dated = [
        (datetime.fromisoformat(pull["pull_request"]["merged_at"] if merged else pull["created_at"]), pull)
        for pull in pulls
    ]
    lines = []
    bots = 0
    for at, pull in sorted(dated, key=lambda entry: entry[0], reverse=True):
        account = pull["user"]
        if _bot(account):
            bots += 1
            continue
        by = plain((account or {}).get("login") or "") or "an unknown author"
        age = ago(at, now)
        draft = ", a draft" if not merged and pull.get("draft") else ""
        when = f"merged {age} ago" if merged else f"waiting {age}"
        lines.append(f"#{pull['number']} by {by}{draft}, {when}: {quoted(pull['title'])}")
    head = f"{'Merged' if merged else 'Open'} pull requests: {total or 'none'}."
    if bots:
        head += f" Bot pull requests not listed: {'at least ' if len(pulls) < total else ''}{bots}."
    return Section(head, tuple(lines), max(0, total - len(pulls)))


def _committed_at(commit: _Object) -> datetime:
    return datetime.fromisoformat(commit["commit"]["committer"]["date"])


def _subject(commit: _Object) -> str:
    subject: str = commit["commit"]["message"]
    return subject.partition("\n")[0].rstrip()


def _commit_line(commit: _Object, now: datetime) -> str:
    by = plain((commit["author"] or {}).get("login") or commit["commit"]["author"]["name"] or "")
    age = ago(_committed_at(commit), now)
    return f"{commit['sha'][:7]} by {by or 'an unknown author'}, {age} ago: {quoted(_subject(commit))}"
