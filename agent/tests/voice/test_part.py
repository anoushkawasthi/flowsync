"""The voice as a part of the running program."""

import asyncio
from pathlib import Path

import pytest
from pydantic import SecretStr

from buildberry.bus import Bus
from buildberry.contracts.events import Meeting, ServiceHealth
from buildberry.contracts.inside import AnswerPiece, MeetingStarted
from buildberry.notes.dialogue import BEGAN_AT
from buildberry.settings import load
from buildberry.sound.socket import line_of
from buildberry.voice import part
from buildberry.voice.sarvam import Sarvam
from buildberry.voice.speak import VoiceSettings

from .conftest import PretendSarvam, Speaker

MEETING = Meeting(id="meeting-1", title="Login", mode="table", people=(), words=(), began_at=BEGAN_AT, length=None)


async def test_it_makes_its_clips_when_a_meeting_starts_and_then_speaks(data: Path, sarvam: PretendSarvam) -> None:
    bus = Bus()
    line = line_of(bus)
    line.on = True
    speaker = Speaker(line)

    def speech(bus: Bus, settings: VoiceSettings) -> Sarvam:
        return Sarvam(SecretStr("made-up-key"), settings.speaker, settings.pace, bus.publish, sarvam.address)

    running = [asyncio.create_task(one) for one in (part.run(bus, speech), speaker.listen(), speaker.speak())]
    try:
        async with asyncio.timeout(10):
            while not bus._subscriptions:  # noqa: ASYNC110
                await asyncio.sleep(0.01)
            bus.publish(MeetingStarted(meeting=MEETING))
            clips = load("voice", VoiceSettings).one_second
            while len(list(data.glob("voices/one-second/*/*.pcm"))) < len(clips):  # noqa: ASYNC110, ASYNC240
                await asyncio.sleep(0.01)
            bus.publish(AnswerPiece(answer="answer-1", text="Postgres hi final hai."))
            while not any(speaker.sent.values()):  # noqa: ASYNC110
                await asyncio.sleep(0.01)
    finally:
        for task in running:
            task.cancel()
        await asyncio.gather(*running, return_exceptions=True)


async def test_without_a_key_it_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_key(bus: Bus, settings: VoiceSettings) -> Sarvam:
        raise part.SettingsError("There's no key for sarvam.")

    bus = Bus()
    health = bus.subscribe(ServiceHealth)
    running = asyncio.create_task(part.run(bus, no_key))
    told = await asyncio.wait_for(anext(health), 10)
    assert (told.name, told.state) == ("voice", "down")
    running.cancel()
    await asyncio.gather(running, return_exceptions=True)
