"""What happened in every call, one JSON line each, in `traces/<day>.jsonl` in the data folder.

They hold what people said and wrote, so they stay on this machine and out of git.
"""

import logging
import os
from collections.abc import Iterator
from datetime import UTC, date
from pathlib import Path
from typing import Literal

from pydantic import AwareDatetime, Field, ValidationError

from ..places import data_folder
from ..settings import Settings
from .options import Tokens, Use
from .quotes import Dropped
from .tools import ToolUse

log = logging.getLogger(__name__)

type Outcome = Literal[
    "ok", "bad_pattern", "refused", "cut_short", "bad_check", "interrupted", "failed", "over_limit", "no_saved_reply"
]
"""What came of a call. `bad_pattern`: the reply doesn't fit the pattern it was asked to follow. `bad_check`: our own
code broke while it checked the reply. `interrupted`: whoever asked stopped listening. `over_limit`: never sent."""


class Trace(Settings):
    """One call, or one try if it was sent more than once."""

    id: str
    at: AwareDatetime = Field(description="When it started.")
    use: Use
    offline: bool
    job: str
    attempt: int = Field(ge=1)
    prompt: str = Field(description="Name and version, such as `judge/v1`.")
    prompt_fingerprint: str
    asked_model: str
    model: str | None = Field(description="The model that answered, as Claude named it.")
    stable: str = Field(description="The part of the input that stays the same between calls.")
    data: str = Field(description="The rest of the input.")
    output: str = Field(description="The reply, exactly as it came.")
    outcome: Outcome
    problem: str = ""
    dropped: tuple[Dropped, ...] = ()
    tools: tuple[ToolUse, ...] = Field(default=(), description="What this reply used or asked for.")
    first_ms: int | None = Field(description="From sending to the first piece of the reply.")
    ms: int
    tokens: Tokens
    usd: float
    usd_is_exact: bool = Field(description="False if the real cost never came, and the most it could be is counted.")
    request: str | None = Field(description="Anthropic's ID for it.")


def folder() -> Path:
    return data_folder("traces")


def write(trace: Trace, hide: str = "") -> None:
    """Add one line. It's written in one go, so lines of several processes don't mix."""
    line = trace.model_dump_json()
    if hide:
        line = line.replace(hide, "[hidden]")
    path = folder() / f"{trace.at.astimezone(UTC).date()}.jsonl"
    file = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.write(file, line.encode() + b"\n")
    finally:
        os.close(file)


def read(since: date | None = None) -> Iterator[Trace]:
    """Every trace from this day on, oldest first. The days are in UTC."""
    for path in sorted(folder().glob("*.jsonl")):
        if since is not None and path.stem < since.isoformat():
            continue
        with path.open(encoding="utf-8") as lines:
            for number, line in enumerate(lines, start=1):
                try:
                    yield Trace.model_validate_json(line)
                except ValidationError:
                    log.warning("%s: line %d isn't a trace and is left out", path, number)
