"""The one way to call Claude.

    claude = Claude()
    answer = await claude.ask("record", prompt("record", 1), talk, reply=Record, check=check_record)

Every call goes through the same steps. The money it could cost is set aside (`limit.py`), the reply is checked against
its pattern and its IDs and quotes against the real records (`quotes.py`), and all of it is written down (`trace.py`).

The job says which model does it and how, in `agent/settings/claude.toml`. The prompt is a file. What people said or
wrote is never part of the prompt: it goes in as `stable` and `data`. `stable` is the part that's the same in the next
call. Claude remembers it and the prompt for five minutes, and then reads them faster and at a lower price.

`stream` is the same for a reply that's used while it comes in, such as one that's spoken:

    async with claude.stream("answer", prompt("answer", 1), question, check=check_answer) as stream:
        async for text in stream:
            ...
    stream.answer

`ask_with_tools` is for a reply that needs something the input doesn't have. Claude can then search the web, or use
functions of this program (`tools.py`).

When there's no usable reply, they all raise one of the errors in `errors.py`.
"""

import asyncio
import json
import logging
import time
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Sequence
from contextlib import aclosing, asynccontextmanager, suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from types import TracebackType
from typing import Any, Self
from uuid import uuid4

import anthropic
import httpx2
from anthropic.types import Message
from pydantic import BaseModel, ValidationError

from ..settings import key, load
from . import offline, tools, trace
from .errors import BadReply, CallFailed, ClaudeError, CounterBroken, LimitReached, NoSavedReply
from .limit import Teller, counter
from .options import ClaudeSettings, Job, Tokens
from .prompts import Prompt
from .quotes import Checker
from .tools import Round, Tool, ToolCall, ToolUse
from .trace import Outcome, Trace

log = logging.getLogger(__name__)

ADDED_TOKENS = 2000
"""More than Anthropic adds to a prompt by itself, such as the text that explains the pattern to follow."""

FIRST_WAIT = 0.5
"""Seconds before the second try. It doubles with each one."""

LONGEST_WAIT = 10.0
"""Seconds between two tries. When Anthropic asks for a longer wait, the call fails instead."""


class _BrokeOff(Exception):
    """The connection ended before the reply did."""


_NETWORK = (anthropic.APIError, httpx2.HTTPError, TimeoutError, _BrokeOff)
"""How it shows that a call didn't reach Claude, or that its reply didn't reach us."""


@dataclass(frozen=True)
class Answer[R]:
    """What came of a call: the checked reply, and the trace of the try that brought it."""

    value: R
    trace: Trace
    tools: tuple[ToolUse, ...] = ()
    """All that was used for it, in every round."""


@dataclass(frozen=True)
class _Tools:
    """What one sending of a call may use."""

    mine: dict[str, Tool[Any]]
    rounds: tuple[Round, ...]
    """What was used before this."""
    last: bool
    """It has to reply now."""
    until: float
    """When all of it has to be done."""

    @property
    def used(self) -> tuple[ToolUse, ...]:
        return tuple(use for one in self.rounds for use in one.uses)


@dataclass
class _Try:
    """One sending of a call, while it's on its way. It becomes one trace."""

    job: str
    how: Job
    prompt: Prompt
    stable: str
    data: str
    number: int
    started: float = field(default_factory=time.monotonic)
    at: datetime = field(default_factory=lambda: datetime.now(UTC))
    first: float | None = None
    output: str = ""
    message: Message | None = None
    """What has come in so far. How many tokens the reply has is only known once there's a `stop_reason`."""
    saved: offline.SavedReply | None = None
    request: str | None = None
    most_usd: float = 0.0
    reservation: int | None = None
    free: bool = False
    """It failed in a way that isn't charged."""
    outcome: Outcome = "interrupted"
    problem: str = ""
    checker: Checker = field(default_factory=Checker)
    tools: _Tools | None = None
    round: Round | None = None
    """It didn't reply yet, but asked for these tools."""

    @property
    def used(self) -> tuple[ToolUse, ...]:
        """What this try used, without the rounds before it."""
        if self.saved is not None:
            return self.saved.tools
        if self.tools is None or self.message is None:
            return ()
        return (*tools.searches(self.message), *(self.round.uses if self.round else ()))

    def failed(self, outcome: Outcome, problem: str) -> None:
        self.outcome, self.problem = outcome, problem

    @property
    def model(self) -> str | None:
        if self.saved is not None:
            return self.saved.model
        return self.message.model if self.message else None

    @property
    def stop(self) -> str | None:
        if self.saved is not None:
            return self.saved.stop
        return self.message.stop_reason if self.message else None

    @property
    def searches(self) -> int:
        """How many were made, as Claude counted them."""
        used = self.message.usage.server_tool_use if self.message else None
        return used.web_search_requests if used else 0

    @property
    def tokens(self) -> Tokens:
        if self.saved is not None:
            return self.saved.tokens
        if self.message is None:
            return Tokens()
        usage = self.message.usage
        return Tokens(
            input=usage.input_tokens,
            cache_write=usage.cache_creation_input_tokens or 0,
            cache_read=usage.cache_read_input_tokens or 0,
            output=usage.output_tokens,
        )


class Stream[R]:
    """A reply while it comes in. Reading it gives its pieces of text. `answer` is there once they've all been read."""

    def __init__(self) -> None:
        self._texts: AsyncGenerator[str]
        self._answer: Answer[R] | None = None
        self._round: Round | None = None

    def __aiter__(self) -> AsyncIterator[str]:
        return self._texts

    @property
    def answer(self) -> Answer[R]:
        if self._answer is None:
            raise RuntimeError("the reply hasn't been read to its end")
        return self._answer


class Claude:
    """Calls Claude for one program. It can be used for many calls at once, in one event loop."""

    def __init__(
        self,
        settings: ClaudeSettings | None = None,
        *,
        replies: offline.Replies | None = None,
        save: bool = False,
        on_trace: Callable[[Trace], None] | None = None,
        http: httpx2.AsyncClient | None = None,
    ) -> None:
        """`replies` is where offline mode finds its replies, if not in the usual folder. `save` adds the ones of real
        calls to them, so it's only for made-up input. `on_trace` gets every trace after it's written. `http` takes the
        place of the network in tests."""
        self.settings = settings or load("claude", ClaudeSettings)
        self.counter = counter(self.settings)
        self._replies = replies or offline.Replies()
        self._save = save
        self._on_trace = on_trace
        self._http = http
        self._anthropic: anthropic.AsyncAnthropic | None = None
        self._key = ""
        self._teller = Teller()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        await self.close()

    async def close(self) -> None:
        if self._anthropic is not None:
            await self._anthropic.close()
            self._anthropic = None

    async def ask[T: BaseModel, R](
        self,
        job: str,
        prompt: Prompt,
        data: str,
        *,
        stable: str = "",
        reply: type[T],
        check: Callable[[T, Checker], R],
    ) -> Answer[R]:
        """Ask for a reply in the pattern `reply`, and wait for all of it.

        `check` turns the reply into what the caller needs. It looks up every ID and quote with the `Checker`, and
        leaves out what isn't there.
        """
        pattern = anthropic.transform_schema(reply)
        stream = self._open(job, prompt, data, stable, pattern, reply.model_validate_json, check)
        async with aclosing(stream._texts):
            async for _ in stream:
                pass
        return stream.answer

    @asynccontextmanager
    async def stream[R](
        self, job: str, prompt: Prompt, data: str, *, stable: str = "", check: Callable[[str, Checker], R]
    ) -> AsyncGenerator[Stream[R]]:
        """Ask for a reply in plain text, and read it while it comes in. Leaving early stops it.

        `check` gets the whole text at the end, and works as in `ask`.
        """
        stream = self._open(job, prompt, data, stable, None, str, check)
        async with aclosing(stream._texts):
            yield stream

    async def ask_with_tools[R](
        self,
        job: str,
        prompt: Prompt,
        data: str,
        *,
        stable: str = "",
        tools: Sequence[Tool[Any]] = (),
        reply: type[BaseModel] | None = None,
        check: Callable[[str, Checker], R],
    ) -> Answer[R]:
        """Ask for a reply, for which Claude may search the web or use these tools, as often as the job
        allows. It comes in one piece: what Claude writes before it uses something isn't part of it.

        `reply` asks for JSON in that pattern instead of plain text. Either way, `check` gets the reply as text.
        The answer says what was used, and whether anything came of it.
        """
        how = self._how(job)
        until = time.monotonic() + how.seconds
        pattern = anthropic.transform_schema(reply) if reply is not None else None
        mine = {tool.name: tool for tool in tools}
        rounds: tuple[Round, ...] = ()
        while True:
            now = _Tools(mine, rounds, last=len(rounds) >= how.rounds, until=until)
            stream = self._open(job, prompt, data, stable, pattern, str, check, now)
            async with aclosing(stream._texts):
                async for _ in stream:
                    pass
            if stream._round is None:
                return stream.answer
            rounds += (stream._round,)

    def _open[T, R](
        self,
        job: str,
        prompt: Prompt,
        data: str,
        stable: str,
        pattern: dict[str, Any] | None,
        parse: Callable[[str], T],
        check: Callable[[T, Checker], R],
        with_tools: _Tools | None = None,
    ) -> Stream[R]:
        stream = Stream[R]()

        async def texts() -> AsyncGenerator[str]:
            for number in range(1, self.settings.tries + 1):
                now = _Try(job, self._how(job), prompt, stable, data, number, tools=with_tools)
                try:
                    async with aclosing(self._send(now, pattern)) as pieces:
                        async for text in pieces:
                            now.first = now.first or time.monotonic()
                            now.output += text
                            yield text
                    if with_tools is not None and now.message is not None and now.stop == "tool_use":
                        asked = tools.calls(now.message)
                        if not asked:
                            now.failed("failed", "the reply stopped for tools but had no tool calls")
                            if number == self.settings.tries or time.monotonic() >= with_tools.until:
                                raise CallFailed(f"Claude didn't answer: {now.problem}.")
                            continue
                        if not with_tools.last:
                            stream._round = now.round = await _use(now.message, asked, with_tools)
                            now.outcome = "ok"
                            return
                    value = self._read(now, parse, check)
                except _NETWORK as error:
                    now.failed("failed", _describe(error))
                    now.free = _is_free(error)
                    wait = _wait(error, number)
                    # Somebody may have used the first pieces of a text already. A pattern is only used when it's whole.
                    started = pattern is None and now.output
                    if wait is None or started or number == self.settings.tries:
                        raise CallFailed(f"Claude didn't answer: {now.problem}.") from error
                except Exception as error:
                    if now.outcome == "interrupted":
                        now.failed("failed", f"{type(error).__name__}: {error}")
                    raise
                else:
                    used = (*(with_tools.used if with_tools else ()), *now.used)
                    stream._answer = Answer(value, self._finish(now), used)
                    return
                finally:
                    if stream._answer is None:
                        self._finish(now)
                await asyncio.sleep(wait)

        stream._texts = texts()
        return stream

    def _how(self, job: str) -> Job:
        """How a job is done right now. From 80% of the live limit, the cheap model does them all."""
        how = self.settings.jobs.get(job)
        if how is None:
            raise ClaudeError(f"There's no job `{job}` in claude.toml.")
        if self.settings.use != "live" or self.settings.offline:
            return how
        if self.counter.money().state in ("nearly_used", "used_up"):
            return how.model_copy(update={"model": self.settings.saving_model})
        return how

    async def _send(self, now: _Try, pattern: dict[str, Any] | None) -> AsyncGenerator[str]:
        """Send it once, and give the pieces of text that come back."""
        if self.settings.offline:
            try:
                now.saved = self._replies.find(now.job, now.prompt, now.stable, now.data)
            except NoSavedReply as error:
                now.failed("no_saved_reply", str(error))
                raise
            for piece in now.saved.text.splitlines(keepends=True):
                yield piece
            return

        client = self._client()
        request = _request(now, pattern)
        self._reserve(now, request)
        left = now.how.seconds if now.tools is None else now.tools.until - time.monotonic()
        opened = client.messages.stream(**request)
        async with asyncio.timeout(left):
            stream = await opened.__aenter__()
        async with stream:
            now.request = stream.request_id
            while True:
                # Only the waiting counts, not the time that whoever reads this takes with each piece.
                waiting = time.monotonic()
                async with asyncio.timeout(left):
                    event = await anext(stream, None)
                left -= time.monotonic() - waiting
                if event is None:
                    break
                if event.type == "message_start" or now.message is not None:
                    now.message = stream.current_message_snapshot
                if event.type == "text" and now.tools is None:
                    yield event.text
        if now.stop is None:
            raise _BrokeOff("the reply broke off")
        if now.tools is not None and now.message is not None and (text := tools.after_the_tools(now.message)):
            yield text

    def _client(self) -> anthropic.AsyncAnthropic:
        if self._anthropic is None:
            self._key = key("claude").get_secret_value()
            # All of it is said here, so nothing in the environment can send the calls or their content elsewhere.
            # The library never tries again by itself: every try has to set its own money aside.
            self._anthropic = anthropic.AsyncAnthropic(
                api_key=self._key,
                base_url="https://api.anthropic.com",
                max_retries=0,
                open_telemetry=False,
                http_client=self._http,
            )
        return self._anthropic

    def _reserve(self, now: _Try, request: dict[str, Any]) -> None:
        price = self.settings.prices.models[now.how.model]
        # A token stands for at least one byte, so there can't be more tokens than bytes.
        most_input = len(json.dumps(request, ensure_ascii=False).encode()) + ADDED_TOKENS
        if count := now.how.searches if now.tools else 0:
            # Claude reads everything again after each search, with what was found so far.
            search = self.settings.prices.search
            found = search.most_tokens * count * (count + 1) // 2
            most_input = (count + 1) * (most_input + now.how.most_tokens) + found
            now.most_usd = search.usd * count
        now.most_usd += price.cost(Tokens(cache_write=most_input, output=now.how.most_tokens))
        try:
            now.reservation = self.counter.reserve(now.job, now.how.model, now.most_usd)
        except LimitReached as error:
            now.failed("over_limit", str(error))
            log.warning("%s: %s", now.job, error)
            raise

    def _read[T, R](self, now: _Try, parse: Callable[[str], T], check: Callable[[T, Checker], R]) -> R:
        """The reply, once it's known to be whole and right."""
        if now.stop == "refusal":
            now.failed("refused", "Claude refused to answer")
            raise BadReply(f"Claude refused to answer ({now.job}).")
        if now.stop != "end_turn":
            now.failed("cut_short", f"the reply stopped early: {now.stop}")
            raise BadReply(f"Claude's reply was cut short ({now.job}, {now.stop}).")
        try:
            parsed = parse(now.output)
        except ValidationError as error:
            now.failed("bad_pattern", str(error))
            raise BadReply(f"Claude's reply doesn't fit its pattern ({now.job}).") from error
        used = (*(now.tools.used if now.tools else ()), *now.used)
        now.checker.pages = tuple(page for use in used if use.tool == tools.WEB_SEARCH for page in use.output.split())
        try:
            value = check(parsed, now.checker)
        except Exception as error:
            now.failed("bad_check", f"{type(error).__name__}: {error}")
            raise
        now.outcome = "ok"
        return value

    def _finish(self, now: _Try) -> Trace:
        """Count what it cost, and write down what happened. It never gets in the way of the reply."""
        usd, exact = self._cost(now)
        if now.reservation is not None:
            try:
                self.counter.settle(now.reservation, usd)
                self._teller.look(self.counter.money())
            except CounterBroken as error:
                log.error("%s: the cost couldn't be written, so $%.4f stays counted (%s)", now.job, now.most_usd, error)
        ended = time.monotonic()
        keep_text = now.how.keep_trace_text
        written = Trace(
            id=uuid4().hex[:12],
            at=now.at,
            use=self.settings.use,
            offline=self.settings.offline,
            job=now.job,
            attempt=now.number,
            prompt=now.prompt.label,
            prompt_fingerprint=now.prompt.fingerprint,
            asked_model=now.how.model,
            model=now.model,
            stable=now.stable if keep_text else "",
            data=now.data if keep_text else "",
            output=now.output if keep_text else "",
            outcome=now.outcome,
            problem=now.problem if keep_text else "",
            dropped=tuple(now.checker.dropped) if keep_text else (),
            tools=now.used if keep_text else (),
            first_ms=None if now.first is None else round((now.first - now.started) * 1000),
            ms=round((ended - now.started) * 1000),
            tokens=now.tokens,
            usd=usd,
            usd_is_exact=exact,
            request=now.request,
        )
        try:
            trace.write(written, hide=self._key)
        except OSError as error:
            log.error("%s: the trace couldn't be written (%s)", now.job, error)
        if now.outcome not in ("ok", "interrupted", "over_limit"):
            log.warning("%s: %s, trace %s", now.job, now.outcome, written.id)
        if now.checker.dropped:
            log.warning("%s: %d IDs or quotes don't exist, trace %s", now.job, len(now.checker.dropped), written.id)
        if keep_text and self._save and not self.settings.offline and now.outcome == "ok" and now.round is None:
            self._replies.save(now.job, _to_save(now))
        if self._on_trace is not None:
            self._on_trace(written)
        return written

    def _cost(self, now: _Try) -> tuple[float, bool]:
        """What this try cost, and whether that's exact. When it isn't known, it's the most it could have been."""
        if now.reservation is None or now.free:
            return 0.0, True
        if now.message is None:
            return now.most_usd, False
        price = self.settings.prices.models.get(now.message.model)
        if price is None:
            log.error("%s: there's no price for %s, so the most is counted", now.job, now.message.model)
            return now.most_usd, False
        if now.stop is not None:
            return price.cost(now.tokens) + now.searches * self.settings.prices.search.usd, True
        if now.tools is not None and now.how.searches:
            return now.most_usd, False  # what it found so far isn't in the count yet
        return min(now.most_usd, price.cost(now.tokens.model_copy(update={"output": now.how.most_tokens}))), False


def _request(now: _Try, pattern: dict[str, Any] | None) -> dict[str, Any]:
    content: list[dict[str, Any]] = []
    if now.stable:
        content.append({"type": "text", "text": now.stable, "cache_control": {"type": "ephemeral"}})
    content.append({"type": "text", "text": now.data})
    output: dict[str, Any] = {"effort": now.how.effort}
    if pattern is not None:
        output["format"] = {"type": "json_schema", "schema": pattern}
    messages: list[dict[str, Any]] = [{"role": "user", "content": content}]
    with_tools: dict[str, Any] = {}
    if now.tools is not None:
        messages += [message for one in now.tools.rounds for message in one.as_sent()]
        offered = [tool.as_sent() for tool in now.tools.mine.values()]
        if now.how.searches:
            offered.append(tools.web_search(now.how.searches))
        if offered:
            with_tools["tools"] = offered
        if now.tools.mine and now.tools.last:
            with_tools["tool_choice"] = {"type": "none"}
    return {
        **({} if now.how.thinking else {"thinking": {"type": "disabled"}}),
        "model": now.how.model,
        "max_tokens": now.how.most_tokens,
        "system": [{"type": "text", "text": now.prompt.text, "cache_control": {"type": "ephemeral"}}],
        "messages": messages,
        "output_config": output,
        **with_tools,
    }


async def _use(message: Message, asked: tuple[ToolCall, ...], with_tools: _Tools) -> Round:
    """Use what Claude asks for, all at once. What was asked before is answered as it was then."""
    left = with_tools.until - time.monotonic()
    known = {(use.tool, use.input): use for use in with_tools.used}
    new = {(call.name, call.as_text): call for call in asked if (call.name, call.as_text) not in known}
    uses = await asyncio.gather(*(tools.use(call, with_tools.mine, left) for call in new.values()))
    known |= zip(new, uses, strict=True)
    return Round(tools.content(message), asked, tuple(known[call.name, call.as_text] for call in asked))


def _to_save(now: _Try) -> offline.SavedReply:
    assert now.message is not None and now.stop is not None
    return offline.SavedReply(
        key=offline.key(now.job, now.prompt, now.stable, now.data),
        prompt=now.prompt.label,
        model=now.message.model,
        stop=now.stop,
        text=now.output,
        tokens=now.tokens,
        tools=(*(now.tools.used if now.tools else ()), *now.used),
    )


def _describe(error: BaseException) -> str:
    if isinstance(error, TimeoutError):
        return "it took too long"
    if isinstance(error, anthropic.APIStatusError):
        return f"{error.status_code} {error.type or 'error'}: {error.message[:300]}"
    return f"{type(error).__name__}: {error}"[:300]


def _is_free(error: BaseException) -> bool:
    """Whether a failed call is sure to cost nothing: it was turned away at the door, or never got there."""
    if isinstance(error, anthropic.APIStatusError):
        return error.status_code == 529 or (400 <= error.status_code < 500 and error.status_code != 408)
    never_there = (httpx2.ConnectError, httpx2.ConnectTimeout)
    return isinstance(error, never_there) or isinstance(error.__cause__, never_there)


def _wait(error: BaseException, number: int) -> float | None:
    """Seconds to wait before it's worth sending again, or None if it isn't."""
    if isinstance(error, TimeoutError | anthropic.APITimeoutError):
        return None  # whoever asked has waited long enough
    wait = FIRST_WAIT * 2 ** (number - 1)
    if isinstance(error, anthropic.APIStatusError):
        headers = error.response.headers
        # An error in the middle of a reply comes with the status 200.
        worth_it = error.status_code in (200, 408, 409, 429) or error.status_code >= 500
        if not worth_it or headers.get("x-should-retry") == "false":
            return None
        with suppress(ValueError):
            wait = max(wait, float(headers.get("retry-after", 0)))
    return wait if wait <= LONGEST_WAIT else None
