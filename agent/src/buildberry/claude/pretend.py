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
class Searched:
    """One search of the web that the server makes, and the addresses it finds."""

    words: str
    pages: tuple[str, ...] = ("https://example.com/news",)
    error: str | None = None
    seconds: float = 0.0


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
    before: str = ""
    """What it writes before it searches."""
    searched: tuple[Searched, ...] = ()
    wants: tuple[tuple[str, dict[str, Any]], ...] = ()
    """The tools it asks for at the end, with their input. `stop` is "tool_use" then."""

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
        index = 1
        if self.before:
            yield event("content_block_start", index=index, content_block={"type": "text", "text": ""})
            yield event("content_block_delta", index=index, delta={"type": "text_delta", "text": self.before})
            yield event("content_block_stop", index=index)
            index += 1
        for number, one in enumerate(self.searched):
            use = {"type": "server_tool_use", "id": f"srvtoolu_{number}", "name": "web_search", "input": {}}
            for part in _asks(index, use, {"query": one.words}):
                yield part
            await asyncio.sleep(one.seconds)
            found: Any = [
                {
                    "type": "web_search_result",
                    "url": page,
                    "title": "A page",
                    "encrypted_content": "x",
                    "page_age": None,
                }
                for page in one.pages
            ]
            if one.error:
                found = {"type": "web_search_tool_result_error", "error_code": one.error}
            result = {"type": "web_search_tool_result", "tool_use_id": use["id"], "content": found}
            yield event("content_block_start", index=index + 1, content_block=result)
            yield event("content_block_stop", index=index + 1)
            index += 2
        yield event("content_block_start", index=index, content_block={"type": "text", "text": ""})
        for piece in self.pieces:
            await asyncio.sleep(self.pause)
            yield event("content_block_delta", index=index, delta={"type": "text_delta", "text": piece})
        if self.error:
            yield event("error", error={"type": self.error, "message": "made up"})
            return
        if self.stop is None:
            return
        yield event("content_block_stop", index=index)
        for number, (name, given) in enumerate(self.wants):
            index += 1
            for part in _asks(index, {"type": "tool_use", "id": f"toolu_{number}", "name": name, "input": {}}, given):
                yield part
        delta = {"stop_reason": self.stop, "stop_sequence": None}
        used: dict[str, Any] = {"output_tokens": self.output}
        if self.searched:
            made = sum(one.error is None for one in self.searched)
            used["server_tool_use"] = {"web_search_requests": made, "web_fetch_requests": 0}
        yield event("message_delta", delta=delta, usage=used)
        yield event("message_stop")


def _asks(index: int, use: dict[str, Any], given: dict[str, Any]) -> tuple[bytes, ...]:
    """The events with which Claude asks for a tool."""
    delta = {"type": "input_json_delta", "partial_json": json.dumps(given)}
    return (
        event("content_block_start", index=index, content_block=use),
        event("content_block_delta", index=index, delta=delta),
        event("content_block_stop", index=index),
    )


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
