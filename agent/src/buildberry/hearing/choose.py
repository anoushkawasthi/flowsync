"""Which way of hearing a meeting gets."""

import logging
from collections.abc import Sequence
from typing import Literal

from ..contracts.events import Meeting, ServiceHealth
from ..settings import SettingsError, key
from .base import Hearing
from .dialogue import Version, lines_of
from .sarvam import Sarvam
from .script import ScriptedHearing
from .service import LiveService, Tell
from .soniox import Soniox
from .words import hearing_settings, words_of

log = logging.getLogger(__name__)

type Name = Literal["soniox", "sarvam"]
SERVICES: dict[Name, type[LiveService]] = {"soniox": Soniox, "sarvam": Sarvam}


def service(name: Name, words: Sequence[str], tell: Tell) -> LiveService:
    """The speech service of this name. It raises `SettingsError` if its key is missing."""
    return SERVICES[name](key(name), words, tell)


def before_a_meeting() -> ServiceHealth:
    """What's known of the hearing while no meeting has asked for it."""
    name = hearing_settings().service
    if name == "off":
        return _health("off", _SWITCHED_OFF)
    return _health("off", f"{SERVICES[name].name} is connected when a meeting starts.")


def _health(state: Literal["off", "down"], note: str) -> ServiceHealth:
    return ServiceHealth(name="hearing", label="Hearing", state=state, note=note)


_SWITCHED_OFF = "It's switched off in agent/settings/hearing.toml, so the sound is only saved."


def hearing_for(meeting: Meeting, tell: Tell, version: Version | None = None) -> Hearing:
    """What the settings say. `version` is set if the meeting is the test dialogue, whose text is known.

    Without a key the meeting goes on without text, and `tell` gets the reason.
    """
    settings = hearing_settings()
    if version and not settings.hear_the_dialogue:
        tell(_health("off", "The text of the test dialogue is known, so it isn't sent to a speech service."))
        return ScriptedHearing(lines_of(version))
    if settings.service == "off":
        tell(_health("off", _SWITCHED_OFF))
        return ScriptedHearing(())
    try:
        return service(settings.service, words_of(meeting, settings), tell)
    except SettingsError as problem:
        log.warning("there will be no text: %s", problem)
        tell(_health("down", str(problem)))
        return ScriptedHearing(())
