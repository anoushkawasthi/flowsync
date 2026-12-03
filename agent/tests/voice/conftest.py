"""A meeting with the real hub, agent and voice, a stand-in for Sarvam, and a page that plays what it's sent."""

import asyncio
import base64
import json
import os
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr, TypeAdapter
from websockets.asyncio.server import Server, ServerConnection, serve

from buildberry.brand import brand
from buildberry.bus import Bus
from buildberry.called.agent import TAKEN as FOR_THE_AGENT
from buildberry.called.agent import Agent
from buildberry.called.calls import called_settings
from buildberry.called.dialogue import decisions, record_of
from buildberry.claude import client
from buildberry.claude.pretend import Reply
from buildberry.claude.pretend import Server as ClaudeServer
from buildberry.contracts.base import Pattern
from buildberry.contracts.events import AgentChanged, Answer, Heard, Line, Meeting, ServiceHealth
from buildberry.contracts.inside import MeetingStarted, RecordWritten, SoundReached
from buildberry.contracts.sound import (
    MICROPHONE_BYTES,
    VOICE_BYTES,
    Play,
    Played,
    PlaySent,
    SoundFromProgram,
    SoundHello,
    StopPlaying,
    pack_piece,
    unpack_piece,
)
from buildberry.hub.engine import Engine, HubSettings
from buildberry.hub.state import State
from buildberry.hub.store import Store
from buildberry.notes.dialogue import BEGAN_AT
from buildberry.sound.socket import Connection, SoundLine, line_of
from buildberry.voice.chimes import chime_in, chime_out
from buildberry.voice.own import own_words
from buildberry.voice.sarvam import Sarvam
from buildberry.voice.speak import TAKEN, Voice, VoiceSettings

HUB = HubSettings(port=8790, pages="", last_words_seconds=0.05, busy_load=1000, busy_memory_mb=0)
NAME = brand().agent.name
POSTGRES = "decision-sessions-in-postgres"
ANSWER = (f"records: {POSTGRES}\n", "Ek extra server chalana padta, ", "isliye. ", "Postgres hi final hai.")
WHOLE = "Ek extra server chalana padta, isliye. Postgres hi final hai."
LOUDNESS = 0.1
LETTER = VOICE_BYTES
"""The stand-in takes 20 ms for each letter, so a text of 50 letters is a second of sound."""

FROM_PROGRAM: TypeAdapter[Any] = TypeAdapter(SoundFromProgram)


class PretendSarvam:
    """Speaks any text, in a tone, and knows what it was asked to say."""

    def __init__(self) -> None:
        self.said: list[str] = []
        self.voices: list[dict[str, Any]] = []
        self.opened = 0
        self.headers: list[str | None] = []
        self.breaks = 0
        """How many of the next texts it drops the connection for, in place of speaking them."""
        self.stalls = 0
        """How many of the next texts it takes and says nothing for."""
        self.refuses = False

    async def __aenter__(self) -> "PretendSarvam":
        self._server: Server = await serve(self._talk, "127.0.0.1", 0)
        port = next(iter(self._server.sockets)).getsockname()[1]
        self.address = f"ws://127.0.0.1:{port}"
        return self

    async def __aexit__(self, *_: object) -> None:
        self._server.close()
        await self._server.wait_closed()

    async def _talk(self, socket: ServerConnection) -> None:
        self.opened += 1
        assert socket.request
        self.headers.append(socket.request.headers.get("api-subscription-key"))
        waiting = ""
        async for message in socket:
            asked = json.loads(message)
            match asked["type"]:
                case "config":
                    self.voices.append(asked["data"])
                case "text":
                    waiting += asked["data"]["text"]
                case "flush":
                    self.said.append(waiting)
                    await self._speak(socket, waiting)
                    waiting = ""

    async def _speak(self, socket: ServerConnection, text: str) -> None:
        if self.refuses:
            await socket.send(json.dumps({"type": "error", "data": {"message": "no credits left", "code": 429}}))
            return
        if self.breaks:
            self.breaks -= 1
            await socket.close()
            return
        if self.stalls:
            self.stalls -= 1
            return
        for start in range(0, len(text), 10):
            sound = b"\x00\x10" * (len(text[start : start + 10]) * LETTER // 2)
            await socket.send(json.dumps({"type": "audio", "data": {"audio": base64.b64encode(sound).decode()}}))
        await socket.send(json.dumps({"type": "event", "data": {"event_type": "final"}}))


class Speaker:
    """The page in the room. It plays when the test says so."""

    def __init__(self, line: SoundLine) -> None:
        self._line = line
        self.connection = Connection()
        self.plays: list[str] = []
        self.answers: dict[str, str | None] = {}
        self.sent: dict[str, int] = {}
        """Milliseconds that have arrived of each play."""
        self.sounds: dict[str, bytes] = {}
        self.whole: set[str] = set()
        self.stopped: list[str] = []
        self.heard: dict[str, int] = {}
        self._say(SoundHello(stream="laptop", source="page", page="page-1"))

    def _say(self, message: Pattern) -> None:
        self._line.read(self.connection, message.model_dump_json(), None)

    async def speak(self) -> None:
        """What the microphone hears: nothing, all the time."""
        number = 0
        while not self.connection.closed:
            self._line.read(self.connection, None, pack_piece(number, bytes(MICROPHONE_BYTES)))
            number += 1
            await asyncio.sleep(0.02)

    async def listen(self) -> None:
        while (sent := await self.connection.next()) is not None:
            if isinstance(sent, bytes):
                self.sent[self.plays[-1]] += 20
                self.sounds[self.plays[-1]] += unpack_piece(sent, size=VOICE_BYTES)[1]
                continue
            match FROM_PROGRAM.validate_json(sent):
                case Play(play=play, answer=answer):
                    self.plays.append(play)
                    self.answers[play] = answer
                    self.sent[play], self.sounds[play] = 0, b""
                case PlaySent(play=play):
                    self.whole.add(play)
                case StopPlaying(play=play):
                    self.stopped.append(play)
                    self._say(Played(play=play, heard_ms=self.heard.get(play, 0), state="stopped"))

    def play(self, play: str, until: int | None = None) -> None:
        """Let people hear this much of it, or all that has arrived."""
        self.heard[play] = min(self.sent[play], until if until is not None else self.sent[play])
        over = play in self.whole and self.heard[play] == self.sent[play]
        self._say(Played(play=play, heard_ms=self.heard[play], state="finished" if over else "playing"))

    def lose(self) -> None:
        self._line.lost(self.connection)

    @property
    def spoken(self) -> list[str]:
        """The plays that are answers, and not chimes."""
        return [play for play in self.plays if self.answers[play]]

    @property
    def answer(self) -> str:
        """The play of the newest answer."""
        return self.spoken[-1]

    @property
    def order(self) -> list[str]:
        """What people hear, in order: `in`, `out` and `answer`."""
        chimes = {chime_in(LOUDNESS): "in", chime_out(LOUDNESS): "out"}
        return [
            "answer" if self.answers[play] else next(name for sound, name in chimes.items() if _is(sound, whole))
            for play, whole in self.sounds.items()
        ]


def _is(sound: bytes, sent: bytes) -> bool:
    """Whether this was sent. The last piece is filled up with silence."""
    return sent.startswith(sound) and not any(sent[len(sound) :])


class Room:
    """One run of the program, with a meeting that's on."""

    def __init__(self, data: Path, sarvam: PretendSarvam) -> None:
        self.claude = ClaudeServer([Reply(ANSWER)])
        self.sarvam = sarvam
        self.bus = Bus()
        self.store = Store(data)
        meeting = Meeting(
            id="meeting-login",
            title="Login",
            mode="table",
            people=("Asha", "Kabir"),
            words=(),
            began_at=BEGAN_AT,
            length=None,
        )
        with self.store.in_one_piece():
            self.store.save(State(), State(meeting=meeting))
        self.line = line_of(self.bus)
        self.line.on = True
        self.speaker = Speaker(self.line)
        self.health = self.bus.subscribe(ServiceHealth)
        self.states = self.bus.subscribe(AgentChanged)
        self.everything = self.bus.subscribe(Pattern)
        settings = VoiceSettings(speaker="somebody", pace=1, temperature=0.3, chime_loudness=LOUDNESS)
        speech = Sarvam(
            SecretStr("made-up-key"),
            settings.speaker,
            settings.pace,
            settings.temperature,
            self.bus.publish,
            sarvam.address,
        )
        self.speech = speech
        self.own = own_words(self.bus)
        self.engine = Engine(self.bus, self.store, HUB)
        self.agent = Agent(self.bus, self.claude.claude(), self.store, called_settings())
        self.voice = Voice(self.bus, self.line, speech, self.own, settings)
        self.voice.on = True
        working = (
            self.engine.run(),
            self.agent.run(),
            self.voice.run(),
            self.speaker.listen(),
            self.speaker.speak(),
            self._hand_on(self.agent, FOR_THE_AGENT),
            self._hand_on(self.voice, TAKEN),
        )
        self._running = [asyncio.create_task(one) for one in working]

    def _hand_on(self, to: Agent | Voice, kinds: tuple[type[Pattern], ...]) -> Any:
        messages = self.bus.subscribe(*kinds)

        async def hand_on() -> None:
            async for message in messages:
                if not isinstance(message, MeetingStarted):
                    to.take(message)

        return hand_on()

    async def begin(self) -> None:
        for card in decisions("corrected"):
            self.bus.publish(RecordWritten(record=record_of(card, "corrected")))
        self.bus.publish(SoundReached(at=1000))
        await self.until(lambda: len(self.store.records()) == len(decisions("corrected")))

    async def stop(self) -> None:
        for task in self._running:
            task.cancel()
        await asyncio.gather(*self._running, return_exceptions=True)
        self.store.close()

    async def until(self, there: Any, seconds: float = 5) -> None:
        async with asyncio.timeout(seconds):
            while not there():  # noqa: ASYNC110
                await asyncio.sleep(0.005)

    async def rest(self) -> None:
        """Let everybody take what was published."""
        await asyncio.sleep(0.05)

    def hear(self, text: str, at: int, speaker: str = "speaker-1", settled: bool = True) -> None:
        text = text.replace("{agent}", NAME)
        line = Line(id=f"line-{at}", speaker=speaker, text=text, start=at * 1000, end=at * 1000 + 900, settled=settled)
        self.bus.publish(Heard(at=line.end, line=line))

    async def ask(self, at: int = 2, text: str = "{agent}, Redis kyun reject kiya tha?") -> str:
        """Ask it, and wait until all of its answer has reached the page."""
        answers, spoken = len(self.answers), len(self.speaker.spoken)
        self.hear(text, at)
        await self.until(lambda: len(self.answers) > answers and len(self.speaker.spoken) > spoken)
        await self.until(lambda: self.speaker.answer in self.speaker.whole)
        return self.speaker.answer

    @property
    def answers(self) -> tuple[Answer, ...]:
        return self.engine.snapshot().answers

    @property
    def state(self) -> str:
        return self.engine.snapshot().agent


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in os.environ:
        if name.startswith("BUILDBERRY_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("BUILDBERRY_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("BUILDBERRY_CLAUDE_KEY", "sk-made-up-key")
    monkeypatch.setenv("BUILDBERRY_CALLED_STOP_SECONDS", "0.02")
    monkeypatch.setattr(client, "FIRST_WAIT", 0.0)
    return tmp_path / "data"


@pytest.fixture
async def sarvam() -> AsyncIterator[PretendSarvam]:
    async with PretendSarvam() as pretend:
        yield pretend


@pytest.fixture
async def room(tmp_path: Path, sarvam: PretendSarvam) -> AsyncIterator[Room]:
    room = Room(tmp_path, sarvam)
    await room.begin()
    yield room
    await room.stop()
