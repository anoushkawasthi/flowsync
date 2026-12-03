"""What became of every hand: one file for each meeting, in the folder `hands` of the private data.

A hand has a line when it goes up and another one when it's down. The later line counts. The files are deleted together
with the talk and the agent's answers.
"""

import logging
from datetime import datetime
from pathlib import Path
from typing import Literal

from ..contracts.base import Ms, Pattern
from ..contracts.events import Hand

log = logging.getLogger(__name__)

type Outcome = Literal["called_on", "dismissed", "ignored", "settled"]


class SavedHand(Pattern):
    hand: Hand
    up: Ms
    down: Ms | None = None
    outcome: Outcome | None = None
    """None while it's up."""


def save(folder: Path, meeting: str, hand: SavedHand) -> None:
    with (folder / f"{meeting}.jsonl").open("a", encoding="utf-8") as file:
        file.write(f"{hand.model_dump_json()}\n")


def saved_hands(folder: Path, meeting: str) -> dict[str, SavedHand]:
    """Every hand of this meeting by its ID, the oldest first."""
    path = folder / f"{meeting}.jsonl"
    hands: dict[str, SavedHand] = {}
    for line in path.read_text(encoding="utf-8").splitlines() if path.exists() else ():
        try:
            hand = SavedHand.model_validate_json(line)
        except ValueError:  # the program was stopped while it wrote
            log.warning("a line in %s can't be read", path)
            continue
        hands[hand.hand.id] = hand
    return hands


def forget_hands(folder: Path, before: datetime) -> None:
    """Delete the hands of meetings that had their last one before this."""
    for path in folder.glob("*.jsonl"):
        if path.stat().st_mtime < before.timestamp():
            path.unlink(missing_ok=True)
