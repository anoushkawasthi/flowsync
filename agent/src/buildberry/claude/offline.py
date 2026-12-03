"""Saved replies, so the program and its tests run without a key, a network or money.

There's one file for each job: `replies/<job>.jsonl`. A reply is found by what was asked: the job, the prompt's version
and the input. They're in git, so only replies to made-up input belong here. The agent's name may change, so `{agent}`
stands for it in the files and in what they're found by. `new_keys.py` brings older files up to date.
"""

import hashlib
import json
import re
from pathlib import Path

from ..brand import brand
from ..settings import Settings
from .errors import NoSavedReply
from .options import Tokens
from .prompts import Prompt
from .tools import ToolUse

REPLIES = Path(__file__).parent / "replies"
AGENT = "{agent}"


class SavedReply(Settings):
    key: str
    prompt: str
    model: str
    stop: str
    text: str
    tokens: Tokens
    tools: tuple[ToolUse, ...] = ()
    """What was used for it. It isn't used again."""


def without_name(text: str) -> str:
    """The text with `{agent}` wherever it has the agent's name as a word of its own."""
    return re.sub(rf"(?<!\w){re.escape(brand().agent.name)}(?!\w)", AGENT, text)


def key(job: str, prompt: Prompt, stable: str, data: str) -> str:
    """The same for every name that the agent may have."""
    asked = json.dumps([job, prompt.label, without_name(stable), without_name(data)], ensure_ascii=False)
    return hashlib.sha256(asked.encode()).hexdigest()[:20]


class Replies:
    def __init__(self, folder: Path = REPLIES) -> None:
        self._folder = folder

    def _all(self, job: str) -> dict[str, SavedReply]:
        path = self._folder / f"{job}.jsonl"
        if not path.exists():
            return {}
        lines = path.read_text(encoding="utf-8").splitlines()
        return {reply.key: reply for reply in map(SavedReply.model_validate_json, lines)}

    def find(self, job: str, prompt: Prompt, stable: str, data: str) -> SavedReply:
        try:
            saved = self._all(job)[key(job, prompt, stable, data)]
        except KeyError:
            raise NoSavedReply(f"There's no saved reply of {job} with {prompt.label} for this input.") from None
        return saved.model_copy(update={"text": saved.text.replace(AGENT, brand().agent.name)})

    def save(self, job: str, reply: SavedReply) -> None:
        self._write(job, self._all(job) | {reply.key: reply})

    def move(self, job: str, old: str, new: str) -> bool:
        """Find the reply by its new key from now on. False if it's up to date, or isn't there."""
        replies = self._all(job)
        reply = replies.get(new) or replies.get(old)
        if reply is None or (reply.key == new and reply.text == without_name(reply.text)):
            return False
        moved = reply.model_copy(update={"key": new})
        self._write(job, {one.key: one for one in (moved if one is reply else one for one in replies.values())})
        return True

    def _write(self, job: str, replies: dict[str, SavedReply]) -> None:
        saved = [reply.model_copy(update={"text": without_name(reply.text)}) for reply in replies.values()]
        self._folder.mkdir(parents=True, exist_ok=True)
        content = "".join(f"{reply.model_dump_json(exclude=None if reply.tools else {'tools'})}\n" for reply in saved)
        (self._folder / f"{job}.jsonl").write_text(content, encoding="utf-8")
