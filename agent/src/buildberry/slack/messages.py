"""What the agent writes in a thread, in Block Kit. Each message is a pair: plain text for notifications, and blocks.

Text from people or from Claude is escaped, so it can't make a link or tag anybody.
"""

from collections.abc import Sequence
from typing import Any
from urllib.parse import quote

from ..contracts.decision import SharedDecision
from .drafts import Draft

type Blocks = list[dict[str, Any]]
type Message = tuple[str, Blocks]

FINAL, IDEA, NOT_RIGHT = "final", "idea", "not_right"
REPLACE, KEEP_BOTH, CANCEL = "replace", "keep_both", "cancel"


def escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def link(address: str, record: str, title: str) -> str:
    return f"<{address}/decision?id={quote(record, safe='')}|{escape(title)}>"


def _section(text: str) -> dict[str, Any]:
    return {"type": "section", "text": {"type": "mrkdwn", "text": text}}


def _note(text: str) -> dict[str, Any]:
    return {"type": "context", "elements": [{"type": "mrkdwn", "text": text}]}


def _buttons(draft: str, *buttons: tuple[str, str, str | None]) -> dict[str, Any]:
    elements = []
    for action, label, style in buttons:
        button: dict[str, Any] = {
            "type": "button",
            "action_id": action,
            "value": draft,
            "text": {"type": "plain_text", "text": label},
        }
        if style:
            button["style"] = style
        elements.append(button)
    return {"type": "actions", "block_id": f"draft-{draft}", "elements": elements}


def plain(text: str) -> Message:
    return text, [_section(escape(text))]


def reading() -> Message:
    return plain("Reading the thread…")


def _shown(draft: Draft) -> Blocks:
    lines = [f"*{escape(draft.title)}*", escape(draft.choice)]
    if draft.why:
        lines.append(f"Why: {escape(draft.why)}")
    blocks = [_section("\n".join(lines))]
    if draft.rejected:
        turned_down = "; ".join(
            f"{escape(one.option)} ({escape(one.why)})" if one.why else escape(one.option) for one in draft.rejected
        )
        blocks.append(_section(f"Turned down: {turned_down}"))
    return blocks


def draft(one: Draft, problem: str = "") -> Message:
    note = escape(problem) if problem else "Nothing is saved until somebody presses a button."
    blocks = [
        *_shown(one),
        _buttons(one.id, (FINAL, "Final", "primary"), (IDEA, "Just an idea", None), (NOT_RIGHT, "Not right", None)),
        _note(note),
    ]
    return f"Save this decision? {one.title}", blocks


def comparing(one: Draft) -> Message:
    return f"Comparing with the older decisions: {one.title}", [
        *_shown(one),
        _note("Comparing with the older decisions…"),
    ]


def clash(one: Draft, address: str) -> Message:
    older = "\n".join(f"• {link(address, old.record, old.title)}: {escape(old.reason)}" for old in one.against)
    question = "This goes against an older decision. What should happen?"
    blocks = [
        *_shown(one),
        _section(f"{question}\n{older}"),
        _buttons(
            one.id,
            (REPLACE, "Replace the older one", "primary"),
            (KEEP_BOTH, "Keep both", None),
            (CANCEL, "Cancel", None),
        ),
    ]
    return f"{question} {one.title}", blocks


def saved(record: SharedDecision, by: str, address: str, notes: Sequence[str] = ()) -> Message:
    kind = "an idea" if record.status == "idea" else "final"
    text = f"Saved as {kind} by {escape(by)}: {link(address, record.id, record.title)}"
    blocks = [_section(text), *(_note(escape(note)) for note in notes)]
    return f"Saved as {kind}: {record.title}", blocks


def answer(text: str, used: Sequence[SharedDecision], address: str) -> Message:
    blocks = [_section(escape(text))]
    if used:
        blocks.append(_note("From " + ", ".join(link(address, one.id, one.title) for one in used)))
    return text, blocks
