"""Small things that `talk.py` and `record.py` both do with text."""

import json
import re
import unicodedata
from collections.abc import Container, Iterable
from typing import Any

from ..contracts.events import Line
from ..hub.state import State

LONGEST_ID = 48


def name_for(prefix: str, text: str, taken: Container[str]) -> str:
    """A new ID that says what it's about, such as `card-dark-mode`."""
    letters = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    words = re.sub(r"[^a-z0-9]+", "-", letters).strip("-")
    if len(words) > LONGEST_ID:
        words = words[:LONGEST_ID].rpartition("-")[0] or words[:LONGEST_ID]
    name = f"{prefix}-{words or 'untitled'}"
    number = 1
    while (full := name if number == 1 else f"{name}-{number}") in taken:
        number += 1
    return full


def as_json(value: object) -> str:
    """Text in JSON can't end its own quotation marks, so it can't pass for a part of the prompt."""
    return json.dumps(value, ensure_ascii=False)


def speaker_of(line: Line, state: State) -> str | None:
    """The name of who said it, if somebody has named the voice."""
    speaker = state.speakers.get(line.speaker or "")
    return speaker.name if speaker else None


def line_for_claude(line: Line, state: State) -> dict[str, Any]:
    return {"id": line.id, "who": speaker_of(line, state) or line.speaker, "text": line.text}


def settled_lines(state: State) -> list[Line]:
    """Every line that won't change any more, in the order they were said."""
    said = (line for line in state.lines.values() if line.settled and line.text.strip())
    return sorted(said, key=lambda line: line.start)


def people_in(state: State) -> set[str]:
    """Every name that's known in this meeting."""
    people = set(state.meeting.people) if state.meeting else set()
    people |= {speaker.name for speaker in state.speakers.values() if speaker.name}
    return people | {card.owner for card in state.replay.board.cards if card.owner}


def says(name: str, text: str) -> bool:
    """Whether this name is in the text as a word of its own."""
    return re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.IGNORECASE) is not None


def without_names(text: str, names: Iterable[str]) -> str:
    """The text with people's names taken out."""
    for name in sorted(names, key=len, reverse=True):
        text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", "a teammate", text, flags=re.IGNORECASE)
    return text[:1].upper() + text[1:]
