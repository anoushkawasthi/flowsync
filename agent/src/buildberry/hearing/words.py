"""The words that a speech service should expect, and the settings of the hearing.

The list in `agent/settings/hearing.toml` is for every meeting. The names people see, and the people and words that were
typed when a meeting began, are added to it.
"""

from collections.abc import Iterable
from typing import Literal

from ..brand import brand
from ..contracts.events import Meeting
from ..settings import Settings, load


class HearingSettings(Settings):
    service: Literal["soniox", "sarvam", "off"]
    """Which speech service turns the meeting's sound into text. With `off` there's no text."""
    hear_the_dialogue: bool
    """Send the test dialogue to the service too, in place of its known text."""
    words: tuple[str, ...]
    """Words of the project that a service wouldn't expect, spelled as they should be shown."""


def hearing_settings() -> HearingSettings:
    return load("hearing", HearingSettings)


def special_words(typed: Iterable[str], always: Iterable[str]) -> tuple[str, ...]:
    """The words to expect, each once. Those that were typed for this meeting come first."""
    names = [name.name for name in (brand().agent, brand().product, brand().site, brand().pr_check, brand().extension)]
    return tuple(dict.fromkeys(word.strip() for word in (*typed, *names, *always) if word.strip()))


def words_of(meeting: Meeting, settings: HearingSettings) -> tuple[str, ...]:
    return special_words((*meeting.people, *meeting.words), settings.words)
