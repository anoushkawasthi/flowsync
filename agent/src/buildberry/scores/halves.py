"""Puts each meeting into one of two halves, and never changes it.

Prompts and settings may be improved by what went wrong in one half. The other half is set aside: nobody changes
anything because of it, so it tells whether a change helps in meetings that it wasn't made for.

A meeting gets its half when its spreadsheet is made, before anybody knows how it will score. The first meeting is to
improve with, and then the two halves take turns.
"""

import json
from collections import Counter
from typing import Literal

from pydantic import TypeAdapter

from .folder import scores_folder

type Half = Literal["improve", "aside"]

HALVES: tuple[Half, ...] = ("improve", "aside")
WORDS: dict[Half, str] = {"improve": "to improve with", "aside": "set aside"}

_FILE: TypeAdapter[dict[str, Half]] = TypeAdapter(dict[str, Half])


def half_of(meeting: str) -> Half:
    path = scores_folder() / "halves.json"
    halves = _FILE.validate_json(path.read_bytes()) if path.exists() else {}
    if meeting not in halves:
        so_far = Counter(halves.values())
        halves[meeting] = min(HALVES, key=lambda half: so_far[half])
        new = path.with_suffix(".new")
        new.write_text(json.dumps(halves, indent=2) + "\n", encoding="utf-8")
        new.replace(path)
    return halves[meeting]
