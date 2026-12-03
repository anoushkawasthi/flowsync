"""How a text is spelled for the voice, what the voice service is sent, and how the chimes sound."""

import asyncio
import re

import numpy as np
import pytest
from pydantic import SecretStr

from buildberry.contracts.events import ServiceHealth
from buildberry.hearing.letters import HINDI
from buildberry.voice.chimes import chime_in, chime_out
from buildberry.voice.sarvam import LATE_SECONDS, NoVoice, Sarvam
from buildberry.voice.script import for_the_voice
from buildberry.voice.silence import KEPT_MS, start_of_sound

from .conftest import PretendSarvam


def test_hindi_words_are_spelled_for_the_voice() -> None:
    assert for_the_voice("Abhi decide nahi hua.") == "अभी decide नहीं हुआ."
    assert for_the_voice("Sessions Postgres mein rahenge, JWT nahi.").startswith("Sessions Postgres में")


def test_english_stays_as_it_is() -> None:
    text = "We chose Postgres for the login sessions, because one more server is too much to run."
    assert not re.search(f"[{HINDI}]", for_the_voice(text))


def tone(ms: int) -> bytes:
    return np.full(24 * ms, 4000, np.int16).tobytes()


def test_the_silence_before_the_sound_is_cut_off() -> None:
    quiet = bytes(48 * 200)
    assert start_of_sound(quiet + tone(500)) == 48 * (200 - KEPT_MS)
    assert start_of_sound(quiet) is None
    assert start_of_sound(tone(10)) == 0


class Talker:
    def __init__(self, pretend: PretendSarvam) -> None:
        self.told: list[ServiceHealth] = []
        self.sarvam = Sarvam(SecretStr("made-up-key"), "somebody", 1.1, 0.3, self.told.append, pretend.address)

    async def say(self, text: str) -> int:
        return len(b"".join([some async for some in self.sarvam.say(text)]))


async def test_two_texts_share_a_connection(sarvam: PretendSarvam) -> None:
    talker = Talker(sarvam)
    assert await talker.say("Haan.") > 0
    assert await talker.say("Theek hai.") > 0
    assert sarvam.said == ["Haan.", "Theek hai."]
    assert sarvam.opened == 1
    assert sarvam.headers == ["made-up-key"]
    voice = sarvam.voices[0]
    assert (voice["speaker"], voice["pace"], voice["temperature"]) == ("somebody", 1.1, 0.3)
    assert (voice["output_audio_codec"], voice["speech_sample_rate"]) == ("linear16", 24_000)


async def test_after_a_stop_the_next_text_has_a_clean_connection(sarvam: PretendSarvam) -> None:
    talker = Talker(sarvam)
    speaking = talker.sarvam.say("Yeh bahut lamba jawab hai, aur koi isko beech mein rokta hai.")
    await anext(speaking)
    await speaking.aclose()
    assert await talker.say("Ok") == await talker.say("Ok")
    assert sarvam.opened == 2


async def test_when_the_first_sound_is_late_a_second_connection_speaks(sarvam: PretendSarvam) -> None:
    talker = Talker(sarvam)
    whole = await talker.say("Theek hai.")
    sarvam.stalls = 1
    async with asyncio.timeout(LATE_SECONDS + 1):
        assert await talker.say("Theek hai.") == whole
    assert sarvam.opened == 2
    assert await talker.say("Theek hai.") == whole  # nothing of the late one is left
    assert [one.state for one in talker.told] == ["ok"]


async def test_a_service_that_refuses_is_told_and_comes_back(sarvam: PretendSarvam) -> None:
    talker = Talker(sarvam)
    sarvam.refuses = True
    with pytest.raises(NoVoice, match="no credits"):
        await talker.say("Haan.")
    sarvam.refuses = False
    await talker.say("Haan.")
    assert [one.state for one in talker.told] == ["down", "ok"]


def test_the_chimes_are_two_short_sounds_that_dont_click() -> None:
    both = [np.frombuffer(chime(0.1), "<i2").astype(int) for chime in (chime_in, chime_out)]
    for chime in both:
        assert len(chime) < 24_000 / 2, "under half a second"
        assert abs(np.abs(chime).max() - 0.1 * 32767) <= 1
        assert (chime[0], chime[-1]) == (0, 0)
    assert not np.array_equal(*both)
    assert not any(chime_in(0))
