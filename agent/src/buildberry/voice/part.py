"""The voice, as a part of the running program."""

import asyncio
import logging
from collections.abc import Callable
from contextlib import closing

from ..bus import Bus
from ..contracts.events import Feature, ServiceHealth
from ..contracts.inside import MeetingEnded, MeetingStarted
from ..hub.store import Store
from ..settings import SettingsError, key, load
from ..sound.socket import line_of
from .clips import Clips
from .own import own_words
from .sarvam import Sarvam
from .script import for_the_voice
from .speak import TAKEN, Voice, VoiceSettings

log = logging.getLogger(__name__)

FEATURES: tuple[Feature, ...] = ("voice",)


def sarvam(bus: Bus, settings: VoiceSettings) -> Sarvam:
    return Sarvam(key("sarvam"), settings.speaker, settings.pace, bus.publish)


async def run(bus: Bus, make_speech: Callable[[Bus, VoiceSettings], Sarvam] = sarvam) -> None:
    settings = load("voice", VoiceSettings)
    await asyncio.to_thread(for_the_voice, "haan")  # reading the word lists takes a moment
    with bus.subscribe(*TAKEN) as messages, closing(Store()) as store:
        try:
            speech = make_speech(bus, settings)
        except SettingsError as problem:
            log.warning("answers are only written: %s", problem)
            bus.publish(ServiceHealth(name="voice", label="Voice", state="down", note=str(problem)))
            async for _ in messages:
                pass
            return
        clips = Clips(f"{settings.speaker}-{settings.pace:g}", settings.one_second)
        voice = Voice(bus, line_of(bus), speech, clips, own_words(bus), settings)
        speaking = asyncio.create_task(voice.run())
        ready: asyncio.Task[None] | None = None
        making: asyncio.Task[None] | None = None
        try:
            async for message in messages:
                voice.take(message)
                if isinstance(message, MeetingStarted):
                    voice.muted = store.latest().switches.muted  # it may have been on before the program was started
                    if ready is None:
                        ready = asyncio.create_task(speech.stay_ready())
                        making = asyncio.create_task(clips.make(speech.say))
                elif isinstance(message, MeetingEnded) and ready:
                    ready.cancel()
                    ready = None
        finally:
            tasks = [task for task in (speaking, ready, making) if task]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
