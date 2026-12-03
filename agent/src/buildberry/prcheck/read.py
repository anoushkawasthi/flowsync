"""The reading half: a pull request on GitHub becomes the judge's input, `PullRequestCheck`.

The changed lines come from the diffs that GitHub shows. The decisions come from the newest commit of the repo's
default branch, so a pull request that edits `.buildberry/decisions/` can't change what it's judged against.
"""

import logging
import re
from collections.abc import Iterable
from typing import Any, Literal

from pydantic import ValidationError

from ..contracts.decision import DECISIONS_FOLDER, SharedDecision
from ..contracts.pr_check import ChangedFile, ChangedLine, PullRequestCheck
from .github import GitHub, GitHubError
from .options import PrCheckSettings

log = logging.getLogger(__name__)

HUNK = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")

type Change = Literal["added", "changed", "removed", "renamed"]

CHANGES: dict[str, Change] = {
    "added": "added",
    "copied": "added",
    "modified": "changed",
    "changed": "changed",
    "removed": "removed",
    "renamed": "renamed",
}


def changed_lines(patch: str) -> list[ChangedLine]:
    """The lines of a unified diff, numbered in the old file if removed and in the new one otherwise."""
    lines: list[ChangedLine] = []
    old = new = 0
    in_hunk = False
    for raw in patch.split("\n"):
        if hunk := HUNK.match(raw):
            old, new = int(hunk[1]), int(hunk[2])
            in_hunk = True
            continue
        if not raw or not in_hunk or raw.startswith("\\"):  # "\ No newline at end of file"
            continue
        sign, text = raw[0], raw[1:].removesuffix("\r")
        if sign == "-":
            lines.append(ChangedLine(kind="removed", number=max(old, 1), text=text))
            old += 1
        elif sign == "+":
            lines.append(ChangedLine(kind="added", number=max(new, 1), text=text))
            new += 1
        elif sign == " ":
            lines.append(ChangedLine(kind="same", number=max(new, 1), text=text))
            old += 1
            new += 1
    return lines


def changed_files(entries: Iterable[dict[str, Any]], settings: PrCheckSettings) -> tuple[ChangedFile, ...]:
    """GitHub's list of changed files as `ChangedFile`s.

    A file without a diff, such as a picture, has no lines and isn't complete. So is one cut at `most_lines_per_file`,
    and every one after the pull request has used up `most_lines`. The rest are still read.
    """
    files: list[ChangedFile] = []
    left = settings.most_lines
    for entry in entries:
        change = CHANGES.get(str(entry.get("status")))
        path = str(entry.get("filename") or "").strip()
        if change is None or not path:
            continue
        patch = entry.get("patch")
        if isinstance(patch, str) and "\0" not in patch:
            lines = changed_lines(patch)
            keep = min(len(lines), settings.most_lines_per_file, left)
            complete = keep == len(lines)
            lines = lines[:keep]
            left -= keep
        else:  # GitHub gives no diff for what isn't text, or is too large for it
            lines = []
            complete = change == "renamed" and entry.get("changes") == 0
        old_path = str(entry.get("previous_filename") or "").strip() or None
        files.append(
            ChangedFile(
                path=path,
                old_path=old_path if change == "renamed" else None,
                change=change,
                lines=tuple(lines),
                complete=complete,
            )
        )
    return tuple(files)


async def read_decisions(
    github: GitHub, repo: str, commit: str, settings: PrCheckSettings
) -> tuple[SharedDecision, ...]:
    """Every decision file at that commit. A file that isn't a decision is left out and logged."""
    entries = await github.folder(repo, DECISIONS_FOLDER, commit)
    names = sorted(
        str(entry["name"])
        for entry in entries
        if entry.get("type") == "file" and str(entry.get("name", "")).endswith(".json")
    )
    decisions = []
    for name in names[: settings.most_decisions]:
        text = await github.text(repo, f"{DECISIONS_FOLDER}/{name}", commit)
        try:
            decisions.append(SharedDecision.model_validate_json(text))
        except ValidationError:
            log.warning("%s/%s isn't a decision, so it's left out", DECISIONS_FOLDER, name)
    return tuple(decisions)


async def read_pull_request(github: GitHub, repo: str, number: int, settings: PrCheckSettings) -> PullRequestCheck:
    """Everything the judge needs about one pull request."""
    pull = await github.pull_request(repo, number)
    head = (pull.get("head") or {}).get("sha")
    if not isinstance(head, str):
        raise GitHubError(f"GitHub's answer about pull request {number} has no newest commit.")
    base = await github.main_commit(repo)
    files = changed_files(await github.files(repo, number), settings)
    decisions = await read_decisions(github, repo, base, settings)
    try:
        return PullRequestCheck(
            repo=repo,
            number=number,
            title=str(pull.get("title") or ""),
            body=str(pull.get("body") or ""),
            base=base,
            head=head,
            files=files,
            decisions=decisions,
        )
    except ValidationError:
        raise GitHubError(f"GitHub's answer about pull request {number} doesn't fit together.") from None
