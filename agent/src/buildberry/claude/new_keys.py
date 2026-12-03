"""Brings saved replies up to date that were saved with the agent's real name in their key or their text.

uv run python -m buildberry.claude.new_keys buildberry.called not_corrected
uv run python -m buildberry.claude.new_keys pytest tests/called

It runs the module that's named, offline, and every reply that's asked for meanwhile gets the key it's found by now. So
name something that asks for what it asked when the replies were saved. Nothing is paid for, and it can be run again.
Run it before the agent's name changes: the old keys were made with the name of that time.
"""

import hashlib
import json
import os
import runpy
import sys
from contextlib import suppress
from unittest.mock import patch

from .errors import NoSavedReply
from .offline import Replies, SavedReply, key
from .prompts import Prompt


def old_key(job: str, prompt: Prompt, stable: str, data: str) -> str:
    """What replies were found by when the name was part of it."""
    asked = json.dumps([job, prompt.label, stable, data], ensure_ascii=False)
    return hashlib.sha256(asked.encode()).hexdigest()[:20]


def run(module: str, *words: str) -> tuple[int, int]:
    """How many replies were brought up to date, and how many weren't there at all."""
    moved = missing = 0
    find = Replies.find

    def move_and_find(replies: Replies, job: str, prompt: Prompt, stable: str, data: str) -> SavedReply:
        nonlocal moved, missing
        asked = (job, prompt, stable, data)
        moved += replies.move(job, old_key(*asked), key(*asked))
        try:
            return find(replies, *asked)
        except NoSavedReply:
            missing += 1
            raise

    with (
        patch.dict(os.environ, {"BUILDBERRY_CLAUDE_OFFLINE": "true"}),
        patch.object(Replies, "find", move_and_find),
        patch.object(sys, "argv", [module, *words]),
        suppress(SystemExit),  # such as pytest, when it's done
    ):
        runpy.run_module(module, run_name="__main__", alter_sys=True)
    return moved, missing


if __name__ == "__main__":
    if len(sys.argv) < 2 or "--real" in sys.argv:
        sys.exit(__doc__)
    moved, missing = run(*sys.argv[1:])
    print(f"\n{moved} saved replies were brought up to date. {missing} weren't found.")
    sys.exit(1 if missing else 0)
