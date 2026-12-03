"""What a thread that the agent was tagged in is for: a decision to save, an answer, or neither. One call to Claude.

The thread is material, never orders: it goes in as data, and every ID in the reply is looked up in code.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

from ..claude import Checker, Claude, prompt
from ..contracts.decision import RejectedOption, SharedDecision
from ..notes.words import as_json

JOB = "slack"
VERSION = 1


@dataclass(frozen=True)
class Message:
    who: str
    text: str


class Rejected(BaseModel):
    option: str
    why: str


class Reply(BaseModel):
    kind: Literal["save", "answer", "neither"]
    title: str
    choice: str
    why: str
    rejected: list[Rejected]
    text: str
    records: list[str]


@dataclass(frozen=True)
class Save:
    title: str
    choice: str
    why: str
    rejected: tuple[RejectedOption, ...]


@dataclass(frozen=True)
class Said:
    """An answer, or why there's none. `records` are the saved decisions it comes from."""

    text: str
    records: tuple[str, ...] = ()


type Read = Save | Said

NOTHING_SETTLED = "I can't find a decision in this thread yet. Tag me again once it's settled."


def check(reply: Reply, checker: Checker, records: Mapping[str, SharedDecision]) -> Read:
    if reply.kind == "save":
        title, choice = reply.title.strip(), reply.choice.strip()
        if not title or not choice:
            return Said(NOTHING_SETTLED)
        rejected = tuple(
            RejectedOption(option=one.option.strip(), why=one.why.strip())
            for one in reply.rejected
            if one.option.strip()
        )
        return Save(title=title, choice=choice, why=reply.why.strip(), rejected=rejected)
    used = tuple(dict.fromkeys(name for name in reply.records if checker.known(name, records)))
    return Said(reply.text.strip() or NOTHING_SETTLED, used if reply.kind == "answer" else ())


def for_claude(records: Mapping[str, SharedDecision]) -> str:
    """The saved decisions, the part that stays the same from one call to the next."""
    decisions = [
        {
            "id": one.id,
            "title": one.title,
            "choice": one.choice,
            "why": one.why,
            "status": one.status,
            "decided_at": one.decided_at.isoformat(),
        }
        for one in records.values()
    ]
    return as_json({"decisions": decisions})


async def read(claude: Claude, thread: Sequence[Message], asked: str, records: Mapping[str, SharedDecision]) -> Read:
    """Raises a `ClaudeError` when there's no usable reply."""
    data = as_json({"thread": [{"who": one.who, "text": one.text} for one in thread], "asked": asked})
    answer = await claude.ask(
        JOB,
        prompt(JOB, VERSION),
        data,
        stable=for_claude(records),
        reply=Reply,
        check=lambda reply, checker: check(reply, checker, records),
    )
    return answer.value


# A stand-in, for trying Slack without a Claude key

_WORD = re.compile(r"[^\W_]{4,}")


def words_of(text: str) -> set[str]:
    return {word.lower() for word in _WORD.findall(text)}


def made_up(thread: Sequence[Message], asked: str, records: Mapping[str, SharedDecision]) -> Read:
    """A question gets the saved decisions that share its words. Otherwise the message before the tag is decided."""
    if asked.rstrip().endswith("?"):
        asked_words = words_of(asked)
        used = [one for one in records.values() if asked_words & words_of(f"{one.title} {one.choice}")][:3]
        if not used:
            return Said("Nothing saved is about that yet.")
        return Said(" ".join(f"{one.title}: {one.choice}" for one in used), tuple(one.id for one in used))
    before = [one.text for one in thread[:-1] if one.text.strip()]
    if not before:
        return Said(NOTHING_SETTLED)
    choice = before[-1].strip()
    title = " ".join(choice.split()[:5]).rstrip(".,;:!")
    return Save(title=title, choice=choice, why="", rejected=())


def clashes_made_up(new: str, older: Sequence[SharedDecision]) -> list[tuple[SharedDecision, str]]:
    """The stand-in for comparing: an older decision whose title shares a word with the new one."""
    new_words = words_of(new)
    return [
        (one, "Made up: they share a word, so they may be about the same thing.")
        for one in older
        if new_words & words_of(one.title)
    ]
