"""Hears with Sarvam. Its documents: https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/realtime-streaming

It answers with stretches of talk between two silences. While one goes on, its text comes again and again. The final
text is better, and has times. It can't tell voices apart, so a line has no speaker, and two people who leave no silence
between them are in one line.
"""

import base64
import json
import logging
from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import urlencode

from websockets.asyncio.client import ClientConnection

from ..contracts.sound import MICROPHONE_RATE
from .service import A_PAUSE, Backlog, Conversation, Dropped, Lines, LiveService, Part, Refused

log = logging.getLogger(__name__)

ADDRESS = "wss://api.sarvam.ai/speech-to-text-realtime/ws"
MODEL = "saaras:v4"
RUPEES_A_MINUTE = 0.49
"""Without tax. From https://docs.sarvam.ai/api/getting-started/pricing, checked on 2026-12-02."""

SILENCE = 500
"""Milliseconds without a voice that end a stretch of talk."""
MOST_WORDS = 50
LONGEST_WORD = 64
"""More or longer special words are refused."""
_PINGS_EVERY = 20
"""Seconds of silence between two signs of life. Sarvam ends a connection after 60 without any."""


class Sarvam(LiveService):
    name = "Sarvam"

    address = ADDRESS

    def _headers(self) -> Mapping[str, str]:
        return {"api-subscription-key": self._key.get_secret_value()}

    def _conversation(self, backlog: Backlog, lines: Lines) -> Conversation:
        return _Conversation(backlog, lines, self.address, self._words)


class _Conversation(Conversation):
    def __init__(self, backlog: Backlog, lines: Lines, address: str, words: Sequence[str]) -> None:
        super().__init__(backlog, lines)
        asked = {
            "model": MODEL,
            "language_code": "hi-IN",
            "mode": "codemix",  # English words in English letters, and Hindi ones in Hindi script
            "stream_type": "balanced",
            "sample_rate": MICROPHONE_RATE,
            "silence_duration_ms": SILENCE,
            "return_timestamps": "true",
            "keyterms": json.dumps([word for word in words if len(word) <= LONGEST_WORD][:MOST_WORDS]),
        }
        self._address = f"{address}?{urlencode(asked)}"
        self._began = 0
        """Where the talk that goes on now began, in the service's time."""

    def address(self) -> str:
        return self._address

    async def begin(self, socket: ClientConnection) -> None:
        pass  # everything is in the address

    async def send(self, socket: ClientConnection, samples: bytes) -> None:
        await _tell(socket, "audio_input", audio=base64.b64encode(samples).decode())

    async def send_idle(self, socket: ClientConnection, seconds: int) -> None:
        if seconds == A_PAUSE:  # it settles what it heard only after silence, so it gets some
            for _ in range(2 * SILENCE // 100):  # it refuses messages of more than half a second
                await self.send(socket, self.backlog.silence(100))
        elif seconds % _PINGS_EVERY == 0:
            await _tell(socket, "ping")

    async def send_end(self, socket: ClientConnection) -> None:
        await _tell(socket, "end")

    def answered(self, message: str | bytes) -> bool:
        answer: dict[str, Any] = json.loads(message)
        match answer["event"]:
            case "vad.speech_start":
                self._began = self.backlog.sent
            case "transcript.partial":
                self._hear(answer["text"], self._began, self.backlog.sent, settled=False)
            case "transcript.final":
                start, end = (round(answer[name] * 1000) for name in ("start_s", "end_s"))
                self._hear(answer["text"], start, end, settled=True)
                self.backlog.settle(end)
            case "error" if answer.get("status_code") in (400, 401, 402, 403) or "invalid" in answer["code"]:
                raise Refused(answer["message"])
            case "error" if answer.get("is_fatal"):
                raise Dropped(answer["message"])
            case "error":
                log.warning("Sarvam didn't understand something: %s", answer["message"])
            case "session.end":
                return True
        return False

    def dropped(self) -> None:
        self.lines.hear([])  # what wasn't settled is heard again
        self.backlog.send_again()
        self._began = 0

    def _hear(self, text: str, start: int, end: int, *, settled: bool) -> None:
        if not text.strip():
            self.lines.hear([])
            return
        start, end = self.backlog.clock.span(start, end)
        self.lines.hear([Part(text=text, start=start, end=end, speaker=None, settled=settled)])


async def _tell(socket: ClientConnection, event: str, **more: str) -> None:
    await socket.send(json.dumps({"event": event, **more}))
