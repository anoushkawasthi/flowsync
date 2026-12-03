"""One run of the check: read the pull request, ask the judge, and leave or update one comment.

Only `conflict` is ever shown. `fine` turns an earlier conflict comment into one that says it's fixed, and `not_sure`
leaves everything as it is. The check never approves, blocks or merges anything.
"""

from typing import Any

from ..claude import Claude
from ..judge import judge_change
from .comment import MARKER, conflict_comment, fixed_comment, state
from .github import GitHub
from .options import PrCheckSettings
from .read import read_pull_request

ACTION_LOGIN = "github-actions[bot]"
"""Who writes the comment when the check runs as a GitHub Action."""


async def _our_comment(github: GitHub, repo: str, number: int) -> dict[str, Any] | None:
    """The check's own comment. One with the marker that someone else wrote is never touched."""
    login = await github.login() or ACTION_LOGIN
    for comment in await github.comments(repo, number):
        if (comment.get("user") or {}).get("login") == login and str(comment.get("body", "")).startswith(MARKER):
            return comment
    return None


async def check_pull_request(github: GitHub, claude: Claude, repo: str, number: int, settings: PrCheckSettings) -> str:
    """Run the check once, and say in a few words what it did."""
    change = await read_pull_request(github, repo, number, settings)
    result = await judge_change(claude, change)
    if result.verdict == "not_sure":
        return "not sure, so it stays silent"
    mine = await _our_comment(github, repo, number)
    if result.verdict == "fine":
        if mine is None:
            return "no conflict with a decision"
        shown, named = state(str(mine.get("body", "")))
        if shown != "conflict":
            return "no conflict with a decision"
        await github.edit_comment(repo, int(mine["id"]), fixed_comment(named, change.decisions, change.head))
        return "the conflict is fixed, and the comment says so"
    body = conflict_comment(change, result.conflicts, settings.site_address, settings.github_web)
    if mine is None:
        await github.add_comment(repo, number, body)
        return "it goes against a decision, so it left a comment"
    if mine.get("body") != body:
        await github.edit_comment(repo, int(mine["id"]), body)
        return "it goes against a decision, and the comment is updated"
    return "it goes against a decision, and the comment already says so"
