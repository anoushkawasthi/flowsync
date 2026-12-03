"""Hears with Soniox, which also tells voices apart. Its documents: https://soniox.com/docs/stt/rt/real-time-transcription

It answers with tokens, which are words or parts of words. Those that are final never change. The others come again with
each answer, better each time. After a drop it lets the same stream go on, so the voices keep their labels.
"""

import json
import uuid
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, TypeAdapter
from websockets.asyncio.client import ClientConnection

from ..contracts.sound import MICROPHONE_RATE
from .service import A_PAUSE, Backlog, Conversation, Dropped, Lines, LiveService, Part, Refused

ADDRESS = "wss://stt-rt.soniox.com/transcribe-websocket"
MODEL = "stt-rt-v6"
DOLLARS_AN_HOUR = 0.12
"""For the time the stream is open. From https://soniox.com/pricing, checked on 2026-12-02."""

LONG = 15_000
"""Milliseconds. A line that's longer ends with its sentence, also when the same person talks on."""
SILENCE = 2_000
"""Milliseconds without a word that end a line, such as when listening was paused."""

_ENDS = ("<end>", "<fin>")
"""Tokens that aren't words: what came before them is complete."""
_ASKS_FOR_A_PERSON = (
    "unauthenticated",
    "permission_denied",
    "organization_balance_exhausted",
    "organization_monthly_budget_exhausted",
    "project_monthly_budget_exhausted",
    "invalid_request",
    "model_not_available",
)
_PINGS_EVERY = 5
"""Seconds of silence between two signs of life. Soniox ends a stream after 20 without any."""


class _Token(BaseModel):
    text: str
    start_ms: int = 0
    end_ms: int = 0
    is_final: bool
    speaker: str | None = None


_TOKENS = TypeAdapter(list[_Token])


class Soniox(LiveService):
    name = "Soniox"

    address = ADDRESS

    def _headers(self) -> Mapping[str, str]:
        return {"Authorization": f"Bearer {self._key.get_secret_value()}"}

    def _conversation(self, backlog: Backlog, lines: Lines) -> Conversation:
        return _Conversation(backlog, lines, self.address, self._words)


@dataclass(frozen=True, slots=True)
class _Message:
    number: int
    content: bytes | str
    end: int
    """Where the sound that had been sent with it ends, in the stream's time."""


class _Conversation(Conversation):
    def __init__(self, backlog: Backlog, lines: Lines, address: str, words: Sequence[str]) -> None:
        super().__init__(backlog, lines)
        self._address = address
        self._start = {
            "model": MODEL,
            "audio_format": "pcm_s16le",
            "num_channels": 1,
            "sample_rate": MICROPHONE_RATE,
            "language_hints": ["hi", "en"],
            "context": {
                "general": [{"key": "domain", "value": "software development"}],
                "terms": list(words),
            },
            "enable_speaker_diarization": True,
            "enable_endpoint_detection": True,
            "enable_reconnect": True,
        }
        self._new_stream()

    def _new_stream(self) -> None:
        self._name = uuid.uuid4().hex[:8]  # a new stream numbers the voices anew, so they need other IDs
        self._voices: set[str] = set()
        """The voices that have said more than a word. One alone often seems to be somebody new."""
        self._reconnect: dict[str, str] = {}
        self._last_answer = 0
        self._sent: deque[_Message] = deque()
        self._number = 0
        self._milliseconds = 0
        self._final: list[_Token] = []
        """The final tokens of lines that aren't settled yet."""

    def address(self) -> str:
        return self._reconnect.get("reconnect_url", self._address)

    async def begin(self, socket: ClientConnection) -> None:
        if not self._reconnect:
            await socket.send(json.dumps(self._start))
            return
        token = self._reconnect["reconnect_token"]
        await socket.send(json.dumps({"type": "reconnect", "reconnect_token": token, "last_seq": self._last_answer}))
        answer = json.loads(await socket.recv())
        if answer.get("type") != "reconnected":
            self._reconnect = {}  # the stream is over, so the next connection starts another
            raise Dropped(answer.get("error_message") or "the stream couldn't go on")
        self._reconnect["reconnect_token"] = answer["reconnect_token"]
        for message in self._sent:
            if message.number > answer["last_request"]:
                await socket.send(message.content)

    async def _send(self, socket: ClientConnection, content: bytes | str, milliseconds: int = 0) -> None:
        """Send something that the stream counts, and keep it in case it doesn't arrive."""
        self._number += 1
        self._milliseconds += milliseconds
        self._sent.append(_Message(self._number, content, self._milliseconds))
        await socket.send(content)

    async def send(self, socket: ClientConnection, samples: bytes) -> None:
        await self._send(socket, samples, len(samples) * 1000 // (2 * MICROPHONE_RATE))

    async def send_idle(self, socket: ClientConnection, seconds: int) -> None:
        if seconds == A_PAUSE:
            await self._send(socket, json.dumps({"type": "finalize"}))
        elif seconds % _PINGS_EVERY == 0:
            await socket.send(json.dumps({"type": "ping"}))  # not counted

    async def send_end(self, socket: ClientConnection) -> None:
        if not self._sent or self._sent[-1].content != "":
            await self._send(socket, "")

    def answered(self, message: str | bytes) -> bool:
        answer: dict[str, Any] = json.loads(message)
        if problem := answer.get("error_type") or answer.get("error_code"):
            self._reconnect = {}
            why = answer.get("error_message") or str(problem)
            raise Refused(why) if problem in _ASKS_FOR_A_PERSON else Dropped(why)
        match answer.get("type"):
            case "reconnect":
                self._reconnect = {name: answer[name] for name in ("reconnect_token", "reconnect_url")}
                return False
            case "pong":
                return False
        self._last_answer = answer.get("seq", self._last_answer)
        self.behind = self._milliseconds - answer["total_audio_proc_ms"]
        self._hear(_TOKENS.validate_python(answer.get("tokens", [])))
        self.backlog.settle(answer["final_audio_proc_ms"])
        while self._sent and self._sent[0].content != "" and self._sent[0].end <= answer["final_audio_proc_ms"]:
            self._sent.popleft()
        return bool(answer.get("finished"))

    def dropped(self) -> None:
        if self._reconnect:
            return
        self._hear([], nothing_follows=True)
        self.backlog.send_again()
        self._new_stream()

    def _hear(self, tokens: list[_Token], *, nothing_follows: bool = False) -> None:
        self._final += [token for token in tokens if token.is_final]
        groups = self._in_lines([*self._final, *(token for token in tokens if not token.is_final)])
        # A line is complete when what comes after it is final too.
        complete = 0
        while complete < len(groups):
            after = groups[complete + 1] if complete + 1 < len(groups) else None
            if not (nothing_follows or groups[complete][-1].text in _ENDS or (after and after[0].is_final)):
                break
            complete += 1
        self.lines.hear(
            [
                self._part(words, settled=place < complete)
                for place, group in enumerate(groups)
                if (words := [token for token in group if token.text not in _ENDS])
                and any(letter.isalnum() for token in words for letter in token.text)  # a mark alone isn't talk
            ]
        )
        del self._final[: sum(len(group) for group in groups[:complete])]

    def _in_lines(self, tokens: list[_Token]) -> list[list[_Token]]:
        groups: list[list[_Token]] = []
        for token in tokens:
            if groups and (token.text in _ENDS or not self._begins_a_line(groups[-1], token)):
                groups[-1].append(token)
            else:
                groups.append([token])
        return groups

    def _begins_a_line(self, line: list[_Token], token: _Token) -> bool:
        last = line[-1]
        if last.text in _ENDS or last.speaker != token.speaker:
            return True
        between = self.backlog.clock.span(last.end_ms, token.start_ms)
        if between[1] - between[0] > SILENCE:
            return True
        return (
            token.start_ms - line[0].start_ms > LONG
            and token.text.startswith(" ")
            and last.text.rstrip().endswith((".", "?", "!", "।"))
        )

    def _part(self, words: list[_Token], *, settled: bool) -> Part:
        start, end = self.backlog.clock.span(words[0].start_ms, words[-1].end_ms)
        text, voice = "".join(token.text for token in words), words[0].speaker
        if voice and len(text.split()) > 1:
            self._voices.add(voice)
        return Part(
            text=text,
            start=start,
            end=end,
            speaker=f"speaker-{self._name}-{voice}" if voice in self._voices else None,
            settled=settled,
        )
