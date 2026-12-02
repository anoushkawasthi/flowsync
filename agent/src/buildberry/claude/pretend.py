"""A stand-in for Anthropic's server, so tests run the real library and all of the wrapper without a key or a network.

    server = Server([Reply(("Haan, ", "theek hai."))])
    claude = server.claude()

It needs `BUILDBERRY_CLAUDE_KEY` to be set to anything, and it spends from the counter like real calls do. So a test
sets `BUILDBERRY_DATA` to a folder of its own first.
"""

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import Any

import httpx2

from ..settings import load
from .client import Claude
from .options import ClaudeSettings
from .trace import Trace


def event(kind: str, **content: Any) -> bytes:
    return f"event: {kind}\ndata: {json.dumps({'type': kind, **content})}\n\n".encode()


@dataclass
class Reply:
    """One reply of the server, as the events it would send."""

    pieces: tuple[str, ...] = ('{"word": "haan"}',)
    stop: str | None = "end_turn"
    model: str | None = None
    input: int = 100
    cache_write: int = 0
    cache_read: int = 0
    output: int = 50
    error: str | None = None
    pause: float = 0.0
    """Seconds before each piece."""

    async def events(self, model: str) -> AsyncIterator[bytes]:
        usage = {
            "input_tokens": self.input,
            "cache_creation_input_tokens": self.cache_write,
            "cache_read_input_tokens": self.cache_read,
            "output_tokens": 1,
        }
        message: dict[str, Any] = {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": self.model or model,
            "content": [],
            "stop_reason": None,
            "stop_sequence": None,
            "usage": usage,
        }
        yield event("message_start", message=message)
        thinking = {"type": "thinking", "thinking": "", "signature": ""}
        yield event("content_block_start", index=0, content_block=thinking)
        yield event("content_block_stop", index=0)
        yield event("content_block_start", index=1, content_block={"type": "text", "text": ""})
        for piece in self.pieces:
            await asyncio.sleep(self.pause)
            yield event("content_block_delta", index=1, delta={"type": "text_delta", "text": piece})
        if self.error:
            yield event("error", error={"type": self.error, "message": "made up"})
            return
        if self.stop is None:
            return
        yield event("content_block_stop", index=1)
        delta = {"stop_reason": self.stop, "stop_sequence": None}
        yield event("message_delta", delta=delta, usage={"output_tokens": self.output})
        yield event("message_stop")


class Body(httpx2.AsyncByteStream):
    def __init__(self, events: AsyncIterator[bytes]) -> None:
        self._events = events

    async def __aiter__(self) -> AsyncIterator[bytes]:
        async for one in self._events:
            yield one


@dataclass
class Server:
    """Gives out these replies in turn, and the last one from then on. An error is raised, a number is a status."""

    replies: list[Reply | Exception | int] = field(default_factory=lambda: [Reply()])
    asked: list[dict[str, Any]] = field(default_factory=list)
    headers: list[httpx2.Headers] = field(default_factory=list)
    traces: list[Trace] = field(default_factory=list)
    answer_headers: dict[str, str] = field(default_factory=dict)
    on_asked: Callable[[], None] = lambda: None
    """Called when a request has arrived."""

    async def _handle(self, request: httpx2.Request) -> httpx2.Response:
        assert str(request.url) == "https://api.anthropic.com/v1/messages"
        asked = json.loads(request.content)
        self.asked.append(asked)
        self.headers.append(request.headers)
        self.on_asked()
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        headers = {"request-id": "req_1", **self.answer_headers}
        if isinstance(reply, int):
            error = {"type": "error", "error": {"type": "made_up", "message": "no"}}
            return httpx2.Response(reply, json=error, headers=headers)
        headers["content-type"] = "text/event-stream"
        return httpx2.Response(200, stream=Body(reply.events(asked["model"])), headers=headers)

    def claude(self, **changes: Any) -> Claude:
        """Claude with this server in place of the real one. `changes` are settings."""
        http = httpx2.AsyncClient(transport=httpx2.MockTransport(self._handle))
        return Claude(load("claude", ClaudeSettings).model_copy(update=changes), http=http, on_trace=self.traces.append)
