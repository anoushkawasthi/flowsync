"""Speaks the answers, one after another, and says how much of them was heard.

An answer is spoken while it's still being written: first its first few words, and from then on a sentence at a time, as
long as there's enough sound in hand. What the meeting remembers as said is only what the speaker really played.
"""

import asyncio
import logging
import time
from collections import deque
from collections.abc import AsyncGenerator
from contextlib import aclosing, suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Literal, Protocol

from pydantic import Field

from ..bus import Bus
from ..called.conversation import ConversationBegan, ConversationOver
from ..contracts.base import Pattern
from ..contracts.events import AgentChanged, AgentState, Answer, AnswerGiven, Ask, Heard, Mute, StopSpeaking
from ..contracts.inside import AnswerPiece, MeetingEnded, MeetingStarted, SoundReached
from ..contracts.sound import VOICE_RATE
from ..settings import Settings
from ..sound.socket import Play, SoundLine
from . import timings
from .chimes import chime_in, chime_out
from .own import OwnWords, Stretch
from .sarvam import NoVoice
from .script import for_the_voice
from .silence import start_of_sound
from .timings import Timing

log = logging.getLogger(__name__)

TAKEN: tuple[type[Pattern], ...] = (
    MeetingStarted,
    MeetingEnded,
    SoundReached,
    Heard,
    Ask,
    Mute,
    StopSpeaking,
    AgentChanged,
    AnswerPiece,
    AnswerGiven,
    ConversationBegan,
    ConversationOver,
)
"""What it has to be handed, in the order it was published."""

BYTES_IN_MS = VOICE_RATE * 2 // 1000
IN_HAND_SECONDS = 0.8
"""With less sound than this still to play, the next words are spoken without waiting for the end of the sentence."""
NEXT_WORDS_SECONDS = 15.0
"""An answer that isn't written on for this long has ended."""
SILENT_SECONDS = 2.0
"""How long it's waited for the speaker to say that it's silent."""
LOOK_SECONDS = 0.03
"""How often it's looked whether the speaker has begun."""
NO_SPEAKER = ("off", "reconnecting")
"""While the sound is like this, answers are only written."""
LETTER_MS = 70
"""About how long a letter takes to say, for a text whose sound was never made to its end."""
A_QUESTION_AGO = 15.0
"""A line that ended longer ago than this isn't what was asked just now."""


class VoiceSettings(Settings):
    speaker: str
    pace: float = Field(ge=0.5, le=2)
    temperature: float = Field(ge=0.01, le=1)
    chime_loudness: float = Field(ge=0, le=1)


class Speech(Protocol):
    """A service that speaks."""

    def say(self, text: str) -> AsyncGenerator[bytes]: ...


@dataclass
class _Asked:
    """What's measured about the question that's being answered. The times are of `time.monotonic`."""

    over: float
    typed: bool
    understood: float | None = None


@dataclass
class _Spoken:
    """One answer on its way through the speaker."""

    id: str
    asked: _Asked
    first_words: float
    waiting: deque[str] = field(default_factory=deque)
    """What's still to be spoken."""
    more: asyncio.Event = field(default_factory=asyncio.Event)
    given: Answer | None = None
    """The whole answer, once it's written."""
    voice: Literal["waiting", "speaking", "finished", "cut_off", "off"] = "waiting"
    parts: list[tuple[str, int]] = field(default_factory=list)
    """What was sent to the speaker, and where each part ends in milliseconds."""
    play: Play | None = None
    stopped: bool = False

    @property
    def sent_ms(self) -> int:
        return self.parts[-1][1] if self.parts else 0

    @property
    def said(self) -> str:
        """What was heard of it, in whole words."""
        heard, began, said = self.play.heard_ms if self.play else 0, 0, ""
        for text, end in self.parts:
            if heard >= end:
                said += text
            elif heard > began:
                words = text.split(" ")
                said += " ".join(words[: int(len(words) * (heard - began) / (end - began))])
            began = end
        return said.strip()


class Voice:
    def __init__(self, bus: Bus, line: SoundLine, speech: Speech, own: OwnWords, settings: VoiceSettings) -> None:
        self._bus = bus
        self._line = line
        self._speech = speech
        self._own = own
        self._settings = settings
        self.on = False
        """Whether a meeting is on."""
        self.muted = False
        self._mine: list[AgentChanged] = []
        """What this said about the agent and hasn't come back to it."""
        self._thinking = False
        self._thinks_meanwhile = False
        """The agent has begun with the next question while this is still speaking."""
        self._answers: dict[str, _Spoken] = {}
        """Those that aren't over."""
        self._to_speak: asyncio.Queue[_Spoken] = asyncio.Queue()
        self._over: deque[str] = deque(maxlen=20)
        """Answers that nothing more is spoken of."""
        self._cut: dict[str, _Spoken] = {}
        """Those that are over and still being written, for the board."""
        self._making: asyncio.Task[None] | None = None
        """Getting the sound of the answer that's spoken now."""
        self._chime: Play | None = None
        """The last one that was played."""
        self._chimed_in = False
        """People heard that a conversation began, and not yet that it's over."""
        self._timing: set[asyncio.Task[None]] = set()
        """Finding out when each answer was heard."""
        self._zero: float | None = None
        """When the meeting's sound began, if nothing of it had ever been late."""
        self._asked_at: tuple[float, bool] | None = None
        """When the last question ended, and whether it was typed."""
        self._asked: _Asked | None = None

    def take(self, message: Pattern) -> None:
        match message:
            case MeetingStarted():
                self.on, self.muted, self._zero = True, False, None
                self._chimed_in = False
            case MeetingEnded():
                self.on = False
                self._stop()
                self._stop_the_chime()
            case SoundReached():
                zero = time.monotonic() - message.at / 1000
                self._zero = zero if self._zero is None else min(self._zero, zero)
            case Heard(line=line) if line.settled and line.text and self._zero is not None:
                ended = self._zero + line.end / 1000
                if self._asked_at is None or ended > self._asked_at[0]:  # an old line can come again
                    self._asked_at = ended, False
            case Ask(text=str()):
                self._asked_at = time.monotonic(), True
            case Mute():
                self.muted = message.on
                if message.on:
                    self._stop()
                    self._stop_the_chime()
            case StopSpeaking():
                self._stop()
            case AgentChanged():
                if not self._is_mine(message):
                    self._agent_is(message.state)
            case AnswerPiece():
                self._write_on(message)
            case AnswerGiven(answer=answer) if answer.voice == "off" and not answer.said:
                self._given(answer)
            case ConversationBegan():
                self._chimed_in = self._play_a_chime(chime_in(self._settings.chime_loudness))
            case ConversationOver() if self._chimed_in:
                self._chimed_in = False
                self._play_a_chime(chime_out(self._settings.chime_loudness))

    async def run(self) -> None:
        """Speak what's asked for, until it's cancelled."""
        while True:
            one = await self._to_speak.get()
            try:
                await self._speak(one)
            except Exception:
                log.exception("speaking an answer went wrong")
            self._answers.pop(one.id, None)
            self._over.append(one.id)
            if one.given is None:  # how it ended is said when all of it is there
                self._cut[one.id] = one
            if self._to_speak.empty() and (self._thinks_meanwhile or not self._thinking):
                self._say_it_is("thinking" if self._thinking else "listening")
                self._thinks_meanwhile = False

    @property
    def _speaks(self) -> bool:
        """Whether there's an answer to speak that nobody has stopped."""
        return any(not one.stopped for one in self._answers.values())

    @property
    def _can_be_heard(self) -> bool:
        return self.on and not self.muted and self._line.health().state not in NO_SPEAKER

    # What others publish

    def _say_it_is(self, state: AgentState) -> None:
        self._mine.append(AgentChanged(at=None, state=state))
        self._bus.publish(self._mine[-1])

    def _is_mine(self, message: AgentChanged) -> bool:
        """Whether it's only what this said itself. Then the agent may have begun to think just before."""
        if not any(message is one for one in self._mine):
            return False
        self._mine = [one for one in self._mine if one is not message]
        if message.state == "listening" and self._thinking:
            self._say_it_is("thinking")
        return True

    def _agent_is(self, state: AgentState) -> None:
        speaking = self._speaks
        self._thinking = state == "thinking"
        self._asked = self._what_was_asked(understood=True) if self._thinking else None
        self._thinks_meanwhile = self._thinking and speaking
        if speaking:
            # It was done with writing, or with the question after it, before the speaking was.
            self._say_it_is("speaking")

    def _what_was_asked(self, understood: bool) -> _Asked:
        now = time.monotonic()
        over, typed = self._asked_at or (now, True)
        over = min(over, now) if now - over < A_QUESTION_AGO else now
        return _Asked(over, typed, now if understood else None)

    def _write_on(self, piece: AnswerPiece) -> None:
        self._thinking = self._thinks_meanwhile = False
        one = self._answers.get(piece.answer)
        if one is None:
            if piece.answer in self._over:
                return
            if not self._can_be_heard:
                self._over.append(piece.answer)
                return
            asked, self._asked = self._asked or self._what_was_asked(understood=False), None
            one = self._answers[piece.answer] = _Spoken(piece.answer, asked, time.monotonic())
            self._to_speak.put_nowait(one)
            self._say_it_is("speaking")
        one.waiting.append(piece.text)
        one.more.set()

    def _given(self, answer: Answer) -> None:
        if one := self._answers.get(answer.id) or self._cut.pop(answer.id, None):
            one.given = answer
            one.more.set()
            self._tell(one)

    def _tell(self, one: _Spoken) -> None:
        """Say how far an answer has been spoken."""
        if one.given:
            answer = one.given.model_copy(update={"voice": one.voice, "said": one.said})
            self._bus.publish(AnswerGiven(at=None, answer=answer))

    def _stop(self) -> None:
        """Be silent now."""
        for one in self._answers.values():
            one.stopped = True
            one.more.set()
            if one.play:
                one.play.stop()
        if self._making:
            self._making.cancel()

    # Chimes. They aren't words, so `OwnWords` doesn't hear of them, and what people say over one counts.

    def _play_a_chime(self, samples: bytes) -> bool:
        """False if nobody could hear it. One never comes between the pieces of an answer."""
        if not self._can_be_heard or self._speaks:
            return False
        self._chime = self._line.play()
        self._chime.send(samples)
        self._chime.finish()
        return True

    def _stop_the_chime(self) -> None:
        if self._chime:
            self._chime.stop()
            self._chime = None

    # Speaking

    async def _speak(self, one: _Spoken) -> None:
        if one.stopped:
            one.voice = "cut_off"
            self._tell(one)
            return
        play = one.play = self._line.play(one.id)
        one.voice = "speaking"
        stretch = self._own.begin()
        timing = asyncio.create_task(self._time(one, play))
        self._timing.add(timing)
        timing.add_done_callback(self._timing.discard)
        self._making = asyncio.create_task(self._make(one, play, stretch))
        failed = False
        try:
            await asyncio.wait([self._making])
            if not self._making.cancelled() and (problem := self._making.exception()):
                failed = True
                if not isinstance(problem, NoVoice):
                    log.error("speaking went wrong", exc_info=problem)
            if one.stopped:
                play.stop()
                with suppress(TimeoutError):
                    await asyncio.wait_for(play.done(), SILENT_SECONDS)
            else:
                play.finish()
                await play.done()
        finally:
            self._making.cancel()
            self._making = None
            stretch.end()
        if one.stopped or play.state == "stopped" or failed:
            one.voice = "cut_off" if one.said or one.stopped else "off"
        else:
            one.voice = "finished"
        self._tell(one)

    async def _make(self, one: _Spoken, play: Play, stretch: Stretch) -> None:
        """Get the sound of an answer, and send it on as it comes."""
        while text := await self._next_words(one, play):
            stretch.say(text)
            began, sent, whole = one.sent_ms, 0, False
            try:
                async with aclosing(self._speech.say(for_the_voice(text.strip()))) as sound:
                    async for samples in sound:
                        if not began and not sent:
                            start = start_of_sound(samples)
                            if start is None:
                                continue
                            samples = samples[start:]
                        play.send(samples)
                        sent += len(samples)
                whole = True
            finally:
                ms = sent // BYTES_IN_MS
                one.parts.append((text, began + (ms if whole else max(ms, len(text) * LETTER_MS))))

    async def _next_words(self, one: _Spoken, play: Play) -> str:
        """What to speak next, or nothing at the end of the answer."""
        while one.given is None:
            in_hand = (one.sent_ms - play.heard_ms) / 1000
            if one.waiting and (not one.parts or one.waiting[-1].rstrip()[-1] in ".?!…" or in_hand < IN_HAND_SECONDS):
                break
            if not await self._more(one, in_hand - IN_HAND_SECONDS if one.waiting else NEXT_WORDS_SECONDS):
                break
        text = "".join(one.waiting)
        one.waiting.clear()
        return text

    async def _more(self, one: _Spoken, seconds: float) -> bool:
        """Wait until more of it is written. False if that took too long."""
        one.more.clear()
        with suppress(TimeoutError):
            await asyncio.wait_for(one.more.wait(), seconds)
        return one.more.is_set()

    async def _time(self, one: _Spoken, play: Play) -> None:
        """Write down how long people waited for this answer."""
        began = await _begins(play)
        if began is None:
            return
        asked = one.asked

        def after(moment: float | None) -> int | None:
            return None if moment is None else round((moment - asked.over) * 1000)

        timing = Timing(
            at=datetime.now(UTC) - timedelta(seconds=time.monotonic() - asked.over),
            answer=one.id,
            typed=asked.typed,
            understood=after(asked.understood),
            first_words=round((one.first_words - asked.over) * 1000),
            answer_sound=after(began),
        )
        timings.write(timing)
        log.info("the answer began %.2f s after the question", began - asked.over)


async def _begins(play: Play) -> float | None:
    """When the speaker began with it, or None if it never did."""
    while not play.heard_ms:
        if play.state != "playing":
            return None
        await asyncio.sleep(LOOK_SECONDS)
    return time.monotonic() - play.heard_ms / 1000
