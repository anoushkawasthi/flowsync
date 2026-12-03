"""Saved replies, so the program and its tests run without a key, a network or money.

There's one file for each job: `replies/<job>.jsonl`. A reply is found by what was asked: the job, the prompt's version
and the input. They're in git, so only replies to made-up input belong here. The agent's name may change, so `{agent}`
stands for it in the files.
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

REPLIES = Path(__file__).parent / "replies"
AGENT = "{agent}"


class SavedReply(Settings):
    key: str
    prompt: str
    model: str
    stop: str
    text: str
    tokens: Tokens


def key(job: str, prompt: Prompt, stable: str, data: str) -> str:
    asked = json.dumps([job, prompt.label, stable, data], ensure_ascii=False)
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
        text = re.sub(rf"(?<!\w){re.escape(brand().agent.name)}(?!\w)", AGENT, reply.text)
        replies = self._all(job) | {reply.key: reply.model_copy(update={"text": text})}
        self._folder.mkdir(parents=True, exist_ok=True)
        content = "".join(f"{saved.model_dump_json()}\n" for saved in replies.values())
        (self._folder / f"{job}.jsonl").write_text(content, encoding="utf-8")
