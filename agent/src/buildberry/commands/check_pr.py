"""Check a pull request against the team's decisions, and comment once if it goes against one.

It reads the pull request through GitHub's API and never runs its code. The GitHub token comes from GITHUB_TOKEN or
GH_TOKEN, or else from `gh auth token`. Whatever happens, it ends with one plain line and exit code 0, so it never
blocks a pull request.
"""

import asyncio
import os
import re
import shutil
import subprocess
from typing import Annotated

import typer

from buildberry.brand import brand
from buildberry.claude import Claude, ClaudeError
from buildberry.prcheck.check import check_pull_request
from buildberry.prcheck.github import GitHub, GitHubError
from buildberry.prcheck.options import settings
from buildberry.settings import SettingsError

REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def _token() -> str:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
    if token or not (gh := shutil.which("gh")):
        return token
    try:
        found = subprocess.run([gh, "auth", "token"], capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return found.stdout.strip() if found.returncode == 0 else ""


async def _check(repo: str, number: int) -> str:
    options = settings()
    async with GitHub(_token(), api=options.github_api, seconds=options.seconds) as github, Claude() as claude:
        return await check_pull_request(github, claude, repo, number, options)


def run(
    repo: Annotated[str, typer.Argument(help="The repo, such as `owner/name`.")],
    number: Annotated[int, typer.Argument(min=1, help="The pull request's number.")],
) -> None:
    name = brand().pr_check.name
    if not REPO.match(repo):
        print(f"{name}: {repo!r} isn't a repo such as owner/name, so nothing was checked.")
        return
    try:
        said = asyncio.run(_check(repo, number))
    except GitHubError as error:
        said = f"nothing was checked. {error}"
    except ClaudeError as error:
        said = f"no answer from Claude, so it stays silent. {error}"
    except SettingsError as error:
        said = f"nothing was checked. {error}"
    print(f"{name}: {said}")
