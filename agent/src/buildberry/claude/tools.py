"""What Claude can use before it replies: functions of this program, each with a name, a pattern and a time limit.

    async def count(asked: Cards) -> str: ...

    tool = Tool("count_cards", "How many cards of a kind are on the board.", Cards, count, seconds=2)
    answer = await claude.ask_with_tools("count", prompt("count", 1), question, tools=[tool], check=check)

A tool gets its input and gives back text. It knows nothing of who asked. When it goes wrong, Claude reads what the
problem was, and can ask better or say so. Asking the same again doesn't run it again.

A job says in `claude.toml` how often it may use tools before it has to reply (`rounds`). Searching the web is done by
Anthropic while Claude writes, so it isn't one of these: a job gets it with `searches`.
"""

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any

import anthropic
from anthropic.types import Message
from pydantic import BaseModel, Field, ValidationError

from ..settings import Settings

log = logging.getLogger(__name__)

WEB_SEARCH = "web_search"


class ToolUse(Settings):
    """One use of a tool, or one search of the web."""

    tool: str
    input: str = Field(description="What went in: JSON, or the words that were searched for.")
    output: str = Field(default="", description="What came back. For a search, the addresses of the pages.")
    problem: str = Field(default="", description="Why nothing came back.")
    ms: int | None = Field(default=None, description="Not known for a search.")


@dataclass(frozen=True)
class Tool[T: BaseModel]:
    name: str
    about: str
    """What it's for and when to use it. Claude reads this."""
    takes: type[T]
    run: Callable[[T], Awaitable[str]]
    seconds: float

    def as_sent(self) -> dict[str, Any]:
        return {"name": self.name, "description": self.about, "input_schema": anthropic.transform_schema(self.takes)}


class ToolCall(Settings):
    """Claude asks for a tool."""

    id: str
    name: str
    input: dict[str, Any]

    @property
    def as_text(self) -> str:
        return json.dumps(self.input, ensure_ascii=False, sort_keys=True)


@dataclass(frozen=True)
class Round:
    """Claude asked for tools, and this is what came of it."""

    content: list[dict[str, Any]]
    """All that Claude wrote, as it has to be sent back."""
    calls: tuple[ToolCall, ...]
    uses: tuple[ToolUse, ...]

    def as_sent(self) -> list[dict[str, Any]]:
        results = [
            {
                "type": "tool_result",
                "tool_use_id": call.id,
                "content": use.problem or use.output,
                **({"is_error": True} if use.problem else {}),
            }
            for call, use in zip(self.calls, self.uses, strict=True)
        ]
        return [{"role": "assistant", "content": self.content}, {"role": "user", "content": results}]


async def use(call: ToolCall, tools: Mapping[str, Tool[Any]], seconds: float) -> ToolUse:
    """Use a tool, for its own limit and at most for this many seconds. It never raises what went wrong."""
    started = time.monotonic()

    def done(output: str = "", problem: str = "") -> ToolUse:
        ms = round((time.monotonic() - started) * 1000)
        return ToolUse(tool=call.name, input=call.as_text, output=output, problem=problem, ms=ms)

    tool = tools.get(call.name)
    if tool is None:
        return done(problem=f"There's no tool {call.name}.")
    try:
        taken = tool.takes.model_validate(call.input)
    except ValidationError as error:
        return done(problem=f"The input doesn't fit: {error}")
    limit = min(tool.seconds, seconds)
    try:
        async with asyncio.timeout(limit):
            return done(await tool.run(taken))
    except TimeoutError:
        return done(problem="It took too long.")
    except Exception as error:
        log.warning("the tool %s went wrong", call.name, exc_info=True)
        return done(problem=f"It went wrong: {error}"[:300])


def web_search(most: int) -> dict[str, Any]:
    """Anthropic's own search, as it's sent. Claude may search this often in one reply."""
    return {"type": "web_search_20250305", "name": WEB_SEARCH, "max_uses": most}


def searches(message: Message) -> tuple[ToolUse, ...]:
    """What was searched for in this reply, and which pages came back."""
    asked = {
        block.id: str(block.input.get("query", "")) for block in message.content if block.type == "server_tool_use"
    }
    made = []
    for block in message.content:
        if block.type != "web_search_tool_result":
            continue
        words = asked.pop(block.tool_use_id, "")
        if isinstance(block.content, list):
            pages = "\n".join(page.url for page in block.content)
            made.append(ToolUse(tool=WEB_SEARCH, input=words, output=pages, problem="" if pages else "no pages"))
        else:
            made.append(ToolUse(tool=WEB_SEARCH, input=words, problem=block.content.error_code))
    return (*made, *(ToolUse(tool=WEB_SEARCH, input=words, problem="nothing came back") for words in asked.values()))


def calls(message: Message) -> tuple[ToolCall, ...]:
    """The tools of ours that this reply asks for."""
    return tuple(
        ToolCall(id=block.id, name=block.name, input=dict(block.input))
        for block in message.content
        if block.type == "tool_use"
    )


def after_the_tools(message: Message) -> str:
    """The reply itself. What Claude writes before it uses a tool is about what it's going to do."""
    texts: list[str] = []
    for block in message.content:
        if block.type == "text":
            texts.append(block.text)
        elif block.type != "thinking":
            texts.clear()
    return "".join(texts)


def content(message: Message) -> list[dict[str, Any]]:
    """What Claude wrote, as it's sent back with the results."""
    return [block.to_dict(exclude_none=True) for block in message.content]
