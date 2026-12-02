"""How long people waited for each answer, one JSON line each, in `timings/<day>.jsonl` in the data folder.

All times are milliseconds from the moment the question was over. No words are kept.
"""

import logging
from collections.abc import Iterator
from datetime import UTC
from pathlib import Path

from pydantic import AwareDatetime, Field, ValidationError

from ..contracts.base import AnswerId
from ..places import data_folder
from ..settings import Settings

log = logging.getLogger(__name__)


class Timing(Settings):
    """One answer that was spoken."""

    at: AwareDatetime = Field(description="When the question was over.")
    answer: AnswerId
    typed: bool = Field(description="It was typed, so nobody had to be heard.")
    understood: int | None = Field(description="The question's text was ready and known to be for the agent.")
    first_words: int = Field(description="Claude had written the first words of the answer.")
    first_sound: int | None = Field(description="The speaker said something, also if it was only `one second`.")
    answer_sound: int | None = Field(description="The speaker began with the answer itself.")


def folder() -> Path:
    return data_folder("timings")


def write(timing: Timing) -> None:
    try:
        with (folder() / f"{timing.at.astimezone(UTC).date()}.jsonl").open("a", encoding="utf-8") as file:
            file.write(timing.model_dump_json() + "\n")
    except OSError as error:
        log.error("the times of an answer couldn't be written (%s)", error)


def read() -> Iterator[Timing]:
    """Every answer, the oldest first."""
    for path in sorted(folder().glob("*.jsonl")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            try:
                yield Timing.model_validate_json(line)
            except ValidationError:
                log.warning("%s: line %d isn't a timing and is left out", path, number)
