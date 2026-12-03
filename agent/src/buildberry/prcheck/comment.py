"""The one comment the check leaves on a pull request, in plain GitHub markdown.

Much of what goes into it comes from the pull request: file names, code, and the judge's reason, which was written
after reading the pull request. All of it is shown as text that can't become a link, a mention, a heading or HTML.
"""

import hashlib
import re
from collections.abc import Sequence
from urllib.parse import quote, urlsplit

from ..brand import brand
from ..contracts.decision import SharedDecision
from ..contracts.pr_check import Conflict, PullRequestCheck

MARKER = "<!-- pr-check"
"""Starts every comment of the check, so the next run finds it."""

DECISION_ID = re.compile(r"^decision-[a-z0-9]+(-[a-z0-9]+)*$")
SAFE_PATH = re.compile(r"^[A-Za-z0-9/._~-]*$")
MOST_SHOWN = 3
BREAK = "​"
"""A zero-width space. GitHub doesn't read what's on its two sides as one mention or link."""


def web_address(address: str) -> str | None:
    """A plain http or https address without its query, fragment or last `/`, or None if it isn't one."""
    try:
        base = urlsplit(address.strip())
        port = base.port
    except ValueError:
        return None
    if base.scheme not in ("http", "https") or base.username is not None or base.password is not None:
        return None
    if not base.hostname or not re.match(r"^[A-Za-z0-9.-]+$", base.hostname):
        return None
    path = base.path.rstrip("/")
    if not SAFE_PATH.match(path) or any(part in (".", "..") for part in path.split("/")):
        return None
    host = f"{base.hostname}:{port}" if port is not None else base.hostname
    return f"{base.scheme}://{host}{path}"


def decision_link(address: str, decision: str) -> str | None:
    """`<address>/decision?id=<id>`, or None when the address isn't a plain web address.

    The same rules as the VS Code extension's `decisionLink`: only http and https, no login in it, and the link can
    only go to the address in the setting, so its own query and fragment are dropped.
    """
    base = web_address(address)
    if base is None or not DECISION_ID.match(decision):
        return None
    return f"{base}/decision?id={decision}"


def plain(text: str, most: int = 400) -> str:
    """Text from anywhere, made safe to show: one line, no markdown, no HTML, no links and no mentions."""
    text = " ".join(text.split())
    if len(text) > most:
        text = text[: most - 1].rstrip() + "…"
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = re.sub(r"([\\`*_\[\]()!|~+=-])", r"\\\1", text)
    text = text.replace("@", f"@{BREAK}")  # breaks @mentions and e-mail addresses
    text = text.replace("#", f"#{BREAK}")  # breaks #12, which GitHub links to an issue
    text = re.sub(r":(?=//)", f":{BREAK}", text)  # breaks https://...
    return re.sub(r"(?i)\bwww\.", f"www{BREAK}.", text)


def code(text: str, most: int = 120) -> str:
    """Text as inline code, which GitHub never turns into a link or a mention."""
    text = " ".join(text.split())
    if len(text) > most:
        text = text[: most - 1].rstrip() + "…"
    fence = "`" * (max((len(run) for run in re.findall(r"`+", text)), default=0) + 1)
    pad = " " if text.startswith("`") or text.endswith("`") or not text.strip() else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def _line_link(change: PullRequestCheck, conflict: Conflict, web: str) -> str | None:
    base = web_address(web)
    if base is None:
        return None
    file = next((one for one in change.files if one.path == conflict.file), None)
    removed = file is not None and not any(
        line.number == conflict.line and line.kind != "removed" for line in file.lines
    )
    if removed:  # it's only in the diff
        anchor = hashlib.sha256(conflict.file.encode()).hexdigest()
        return f"{base}/{change.repo}/pull/{change.number}/files#diff-{anchor}L{conflict.line}"
    return f"{base}/{change.repo}/blob/{change.head}/{quote(conflict.file, safe='/')}#L{conflict.line}"


def _signature() -> str:
    name = brand().pr_check
    return f"<sub>{plain(name.name)} · {plain(name.label or '')}</sub>"


def _marker(state: str, decisions: Sequence[str]) -> str:
    return f"{MARKER} state={state} decisions={','.join(decisions)} -->"


def state(body: str) -> tuple[str, tuple[str, ...]]:
    """What a comment of the check showed: `conflict` or `fixed`, and the decisions it named."""
    found = re.match(rf"^{re.escape(MARKER)} state=(\w+) decisions=([a-z0-9,-]*) -->", body)
    if not found:
        return "", ()
    return found[1], tuple(one for one in found[2].split(",") if one)


def conflict_comment(change: PullRequestCheck, conflicts: Sequence[Conflict], site: str, web: str) -> str:
    """What the comment says while the pull request goes against a decision."""
    decisions = {one.id: one for one in change.decisions}
    shown = conflicts[:MOST_SHOWN]
    parts = [
        _marker("conflict", sorted({one.decision for one in conflicts})),
        "**This pull request goes against a decision the team made.**",
    ]
    for conflict in shown:
        decision = decisions[conflict.decision]
        lines = [f"**{plain(decision.title, 120)}**: {plain(decision.choice)}"]
        if decision.why.strip():
            lines.append(f"Why the team chose it: {plain(decision.why)}")
        where = f"{code(conflict.file)} line {conflict.line}"
        link = _line_link(change, conflict, web)
        lines.append(f"Here: {f'[{where}]({link})' if link else where}: {code(conflict.code_words)}")
        lines.append(f"The problem: {plain(conflict.reason)}")
        if page := decision_link(site, decision.id):
            lines.append(f"[Open the decision]({page})")
        parts.append("  \n".join(lines))
    if len(conflicts) > len(shown):
        parts.append(f"And {len(conflicts) - len(shown)} more.")
    parts.append(_signature())
    return "\n\n".join(parts)


def fixed_comment(named: Sequence[str], decisions: Sequence[SharedDecision], head: str) -> str:
    """What the comment says once a new push no longer goes against the decision."""
    titles = [plain(one.title, 120) for one in decisions if one.id in named]
    what = f"**{'**, **'.join(titles)}**" if titles else "a decision the team made"
    return "\n\n".join(
        [
            _marker("fixed", named),
            f"Fixed: as of commit {code(head[:7])}, this pull request no longer goes against {what}.",
            _signature(),
        ]
    )
