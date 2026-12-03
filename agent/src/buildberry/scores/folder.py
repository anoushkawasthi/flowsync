"""Where the spreadsheets and the runs are kept, and the settings."""

from pathlib import Path

from pydantic import Field

from ..places import data_folder
from ..settings import Settings, load


class ScoresSettings(Settings):
    good_calls: float = Field(ge=0, le=1)
    good_uncalled_an_hour: float = Field(ge=0)
    good_wait_seconds: float = Field(gt=0)
    near_lines: int = Field(ge=0)
    call_lines: int = Field(ge=0)
    most_over_estimate: float = Field(ge=1)
    usd_a_line: float = Field(gt=0)
    seconds_a_word: float = Field(gt=0)


def scores_settings() -> ScoresSettings:
    return load("scores", ScoresSettings)


def scores_folder() -> Path:
    return data_folder("scores")


def blank(meeting: str) -> Path:
    """The spreadsheet to fill in."""
    return data_folder("scores", meeting) / "labels.xlsx"


def settled(meeting: str) -> Path:
    """The copy that counts."""
    return data_folder("scores", meeting) / "settled.xlsx"


def labelled() -> list[str]:
    """The meetings that have a settled copy."""
    return sorted(path.parent.name for path in scores_folder().glob("*/settled.xlsx"))
