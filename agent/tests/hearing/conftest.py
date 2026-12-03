"""Stand-ins for the two speech services, on this machine. They know each piece of sound by what's in it."""

import asyncio
import base64
import json
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

import pytest
from pydantic import SecretStr
from websockets.asyncio.server import ServerConnection, serve

from buildberry.contracts.events import Line, ServiceHealth
from buildberry.contracts.sound import MICROPHONE_BYTES, PIECE_MS
from buildberry.hearing import service
from buildberry.hearing.service import LiveService
from buildberry.sound.clock import Piece


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service, "WAITS", (0.01,))
    monkeypatch.setattr(service, "IDLE_SECONDS", 0.05)


def piece(at: int) -> Piece:
    """20 ms of sound that says when it was made."""
    return Piece(at, at.to_bytes(4, "little") * (MICROPHONE_BYTES // 4))


def pieces(*spans: tuple[int, int]) -> list[Piece]:
    return [piece(at) for start, end in spans for at in range(start, end, PIECE_MS)]


@dataclass
class Word:
    """Something said in the sound, at this time in the meeting."""

    text: str
    start: int
    end: int
    speaker: str = "1"


@dataclass
class StandIn:
    """What both stand-ins do. A connection's work is in `talk`."""

    words: list[Word]
    cut_at: list[int] = field(default_factory=list)
    """Times in the meeting. Once the sound gets there, the connection is cut, each time once."""
    asked: list[Any] = field(default_factory=list)
    """What each connection began with."""
    heard: list[int] = field(default_factory=list)
    """When each piece was made that arrived, on all connections."""

    async def talk(self, socket: ServerConnection) -> None:
        raise NotImplementedError

    def listen(self, samples: bytes) -> list[int]:
        pieces = [samples[at : at + MICROPHONE_BYTES] for at in range(0, len(samples), MICROPHONE_BYTES)]
        made = [int.from_bytes(piece[:4], "little") for piece in pieces]
        self.heard += made
        return made

    def cut_now(self, reached: int) -> bool:
        if self.cut_at and reached >= self.cut_at[0]:
            self.cut_at.pop(0)
            return True
        return False


@dataclass
class SonioxStandIn(StandIn):
    """Two streams' worth of Soniox: tokens, the end of an utterance, and going on after a drop."""

    forgets: bool = False
    """It refuses to let a stream go on, so a new one has to start."""
    got: list[int] = field(default_factory=list)
    """When each piece of the stream that's on now was made, in the order it came."""
    messages: int = 0
    answers: list[str] = field(default_factory=list)
    given: int = 0
    """How many words are final."""
    streams: int = 0

    async def talk(self, socket: ServerConnection) -> None:
        first = json.loads(await socket.recv())
        self.asked.append(first)
        if first.get("type") == "reconnect":
            if self.forgets:
                await socket.send(json.dumps({"error_type": "reconnect_failed", "error_message": "The stream ended."}))
                return
            answer = {"type": "reconnected", "reconnect_token": f"token-{len(self.asked)}"}
            await socket.send(json.dumps(answer | {"last_request": self.messages}))
            for missed in self.answers[first["last_seq"] :]:
                await socket.send(missed)
        else:
            self.streams += 1
            self.got, self.answers, self.messages, self.given = [], [], 0, 0
            address = f"ws://127.0.0.1:{socket.local_address[1]}/again"
            await socket.send(json.dumps({"type": "reconnect", "reconnect_token": "token-1", "reconnect_url": address}))
        async for message in socket:
            if isinstance(message, str) and message and json.loads(message)["type"] == "ping":
                await socket.send(json.dumps({"type": "pong"}))
                continue
            self.messages += 1
            if isinstance(message, bytes):
                made = self.listen(message)
                self.got += made
                if self.cut_now(made[-1]):
                    self.answer(final=False)  # it never arrives on this connection
                    socket.transport.abort()
                    return
            await socket.send(self.answer(final=isinstance(message, str), finished=message == ""))
            if message == "":
                return

    def answer(self, *, final: bool, finished: bool = False) -> str:
        """The words whose sound has come. They're final a second later, or at once if that's asked for."""
        places = {made: place * PIECE_MS for place, made in enumerate(self.got)}
        now = len(self.got) * PIECE_MS
        there = [word for word in self.words if word.start in places and word.end - PIECE_MS in places]
        there = [word for word in there if places[word.end - PIECE_MS] + PIECE_MS <= now]
        tokens = []
        done = now if final else 0
        for word in there[self.given :]:
            start, end = places[word.start], places[word.end - PIECE_MS] + PIECE_MS
            is_final = final or end + 1000 <= now
            self.given += is_final
            label = str((int(word.speaker) + self.streams) % 2 + 1)  # each stream numbers the voices in its own way
            tokens.append({"text": word.text, "start_ms": start, "end_ms": end, "is_final": is_final, "speaker": label})
            if is_final:
                done = max(done, end)
                if word.text.endswith((".", "?", "।")):
                    tokens.append({"text": "<end>", "is_final": True})
        answer = {"tokens": tokens, "final_audio_proc_ms": done, "total_audio_proc_ms": now}
        answer["seq"] = len(self.answers) + 1
        self.answers.append(json.dumps(answer | ({"finished": True} if finished else {})))
        return self.answers[-1]


@dataclass
class SarvamStandIn(StandIn):
    """One utterance for each word here, with its times in seconds on this connection."""

    async def talk(self, socket: ServerConnection) -> None:
        assert socket.request
        self.asked.append(socket.request.path)
        got: list[int] = []
        told: set[int] = set()
        async for message in socket:
            said = json.loads(message)
            if said["event"] == "audio_input":
                samples = base64.b64decode(said["audio"])
                if len(samples) > 16_000:
                    await _tell(socket, "error", code="chunk_too_large", message="Too much.", is_fatal=False)
                    continue
                got += self.listen(samples)
                if self.cut_now(got[-1]):
                    socket.transport.abort()
                    return
            for number, word in enumerate(self.words):
                if word.start not in got or number in told:
                    continue
                start = got.index(word.start) * PIECE_MS
                end = start + word.end - word.start
                if len(got) * PIECE_MS >= end + 500 or said["event"] == "end":
                    told.add(number)
                    times = {"start_s": start / 1000, "end_s": end / 1000}
                    await _tell(socket, "transcript.final", utterance_idx=number, text=word.text, **times)
                else:
                    await _tell(socket, "transcript.partial", utterance_idx=number, text=word.text.split()[0])
            if said["event"] == "end":
                await _tell(socket, "session.end", audio_duration_s=len(got) * PIECE_MS / 1000)
                return


async def _tell(socket: ServerConnection, event: str, **more: Any) -> None:
    await socket.send(json.dumps({"event": event, **more}))


@dataclass
class Listener:
    """A service under test and what came out of it."""

    service: LiveService
    health: list[ServiceHealth]

    async def hear(self, sound: Iterable[Piece], pause_before: int | None = None) -> list[Line]:
        """Everything it says. Before the piece at `pause_before`, no sound comes for a while."""

        async def coming() -> AsyncIterator[Piece]:
            for one in sound:
                if one.at == pause_before:
                    await asyncio.sleep(0.3)
                await asyncio.sleep(0)
                yield one

        async with asyncio.timeout(10):
            return [line async for line in self.service.hear(coming())]


@asynccontextmanager
async def listening(
    kind: type[LiveService], talk: Callable[[ServerConnection], Awaitable[None]], words: tuple[str, ...] = ()
) -> AsyncIterator[Listener]:
    health: list[ServiceHealth] = []
    async with serve(talk, "127.0.0.1", 0) as server:
        hearing = kind(SecretStr("a key"), words, health.append)
        hearing.address = f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}/"
        yield Listener(hearing, health)


def settled(lines: Iterable[Line]) -> list[tuple[int, int, str]]:
    return [(line.start, line.end, line.text) for line in lines if line.settled]
