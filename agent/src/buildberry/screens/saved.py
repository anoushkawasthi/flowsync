"""The pictures that cards needed, on disk, and their deleting.

A picture is `screens/<id>.jpg` or `screens/<id>.webp` in the data folder. `screens/<meeting>.json` lists a meeting's
pictures as `Screen`s, which is what `/api/meetings/<meeting>/screens` gives.
"""

import json
import logging
from pathlib import Path

from pydantic import Field, TypeAdapter

from ..contracts.events import Screen, ScreenId
from ..places import data_folder
from ..settings import Settings
from .pictures import ENDINGS, MEDIA_TYPES, Kind

log = logging.getLogger(__name__)

_LIST: TypeAdapter[list[Screen]] = TypeAdapter(list[Screen])
_ID: TypeAdapter[str] = TypeAdapter(ScreenId)


class ScreensSettings(Settings):
    keep_seconds: float = Field(gt=0)
    quiet_seconds: float = Field(gt=0)
    biggest_bytes: int = Field(gt=0)
    widest: int = Field(gt=0)
    tallest: int = Field(gt=0)
    smallest: int = Field(gt=0)


def _folder() -> Path:
    return data_folder("screens")


def _list_file(meeting: str) -> Path:
    return _folder() / f"{meeting}.json"


def screens_of(meeting: str) -> list[Screen]:
    """A meeting's saved pictures, the oldest first. A list that can't be read counts as empty, and is logged."""
    try:
        return _LIST.validate_json(_list_file(meeting).read_bytes())
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as problem:  # pydantic's ValidationError is a ValueError
        log.warning("the list of pictures of %s can't be read, so it counts as empty: %s", meeting, problem)
        return []


def picture_file(screen: str) -> tuple[Path, str] | None:
    """Where a picture is and its media type, if it's there."""
    _ID.validate_python(screen)
    for kind, ending in ENDINGS.items():
        path = _folder() / f"{screen}{ending}"
        if path.is_file():
            return path, MEDIA_TYPES[kind]
    return None


def save_picture(screen: str, kind: Kind, picture: bytes) -> None:
    _write(_folder() / f"{screen}{ENDINGS[kind]}", picture)


def save_list(meeting: str, screens: list[Screen]) -> None:
    _write(_list_file(meeting), json.dumps(_LIST.dump_python(screens, mode="json"), indent=1).encode())


def delete_screens(meeting: str) -> list[Screen]:
    """Delete every picture of a meeting, and its list, and say what was deleted, so the pages can be told. A file that
    can't be deleted is logged, and the rest go."""
    screens = screens_of(meeting)
    paths = [_folder() / f"{screen.id}{ending}" for screen in screens for ending in ENDINGS.values()]
    for path in [*paths, _list_file(meeting)]:
        try:
            path.unlink(missing_ok=True)
        except OSError as problem:
            log.warning("%s couldn't be deleted: %s", path.name, problem)
    return screens


def _write(path: Path, data: bytes) -> None:
    """Nobody ever finds half a file there."""
    unfinished = path.with_suffix(".part")
    unfinished.write_bytes(data)
    unfinished.replace(path)
