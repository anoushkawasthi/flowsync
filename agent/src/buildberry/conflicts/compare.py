"""Finds the older decisions that a new one goes against.

The judge compares it with all of them at once. It's careful, because it's made for talk: between two decisions of a few
words each it often finds the clash and isn't sure. So what it's unsure of gets a second look, at those two alone, and
the board only asks when that says clearly that both can't hold.
"""

import asyncio
import json
import logging
from collections.abc import Sequence

from pydantic import BaseModel

from ..claude import Checker, Claude, ClaudeError, prompt
from ..contracts.decision import SharedDecision
from ..contracts.events import OlderDecision
from ..judge import judge_statement

log = logging.getLogger(__name__)

JOB = "conflict"
VERSION = 1

SETTLED = "We have decided this: {new}"
"""A card says only what was chosen. Without this the judge takes it for a proposal, and is less sure."""


class Reply(BaseModel):
    reason: str
    clash: bool


async def compare(
    claude: Claude, new: str, question: str | None, older: Sequence[SharedDecision]
) -> tuple[OlderDecision, ...]:
    """Those it clearly goes against. `question` is what the new decision answers, if the board says so."""
    result = await judge_statement(claude, SETTLED.format(new=new), older, [question] if question else [])
    reasons = {conflict.decision: conflict.reason for conflict in result.conflicts}
    unsure = [one for one in older if one.id in {conflict.decision for conflict in result.unsure} - reasons.keys()]
    looks = await asyncio.gather(*(look(claude, new, question, one) for one in unsure))
    reasons |= {one.id: reason for one, reason in zip(unsure, looks, strict=True) if reason}
    return tuple(
        OlderDecision(record=one.id, title=one.title, decided_at=one.decided_at, reason=reasons[one.id])
        for one in older
        if one.id in reasons
    )


async def look(claude: Claude, new: str, question: str | None, older: SharedDecision) -> str | None:
    """Why the two can't both hold, or nothing if they can."""

    def check(reply: Reply, _: Checker) -> str | None:
        return reply.reason.strip() or None if reply.clash else None

    data = {
        "older": {
            "title": older.title,
            "choice": older.choice,
            "why": older.why,
            "rejected": [{"option": one.option, "why": one.why} for one in older.rejected],
            "only_while": [condition.text for condition in older.conditions],
        },
        "new": new,
        "answers": question,
    }
    text = json.dumps(data, ensure_ascii=False)
    try:
        return (await claude.ask(JOB, prompt(JOB, VERSION), text, reply=Reply, check=check)).value
    except ClaudeError as error:  # what the judge is sure of still counts
        log.warning("there was no second look at %s: %s", older.id, error)
        return None
