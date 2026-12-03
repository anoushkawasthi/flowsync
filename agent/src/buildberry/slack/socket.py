"""Socket Mode: the program connects to Slack, and Slack sends each event over that connection.

Each envelope is acknowledged at once, before it's handled, as Slack sends it again otherwise. A connection that drops
is opened again after a pause that grows, and at once when Slack says it will close it.
"""

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from typing import Any, Protocol

from websockets.asyncio.client import connect as open_socket
from websockets.exceptions import ConnectionClosed, InvalidHandshake

from .web import SlackError, Web

log = logging.getLogger(__name__)

PAUSES = (1.0, 2.0, 5.0, 10.0, 30.0, 60.0)
"""Seconds before each try after one that failed. The last one is kept from then on."""

PING_SECONDS = 20.0


class Socket(Protocol):
    async def send(self, message: str) -> None: ...

    def __aiter__(self) -> AsyncIterator[str | bytes]: ...


type Connect = Callable[[str], AbstractAsyncContextManager[Socket]]


def connect(url: str) -> AbstractAsyncContextManager[Socket]:
    return open_socket(url, open_timeout=PING_SECONDS, ping_interval=PING_SECONDS, ping_timeout=PING_SECONDS)


type Handle = Callable[[str, dict[str, Any]], Awaitable[None]]
"""Takes the kind of an envelope, such as `events_api`, and what it carries."""


async def listen(
    web: Web,
    handle: Handle,
    *,
    on_state: Callable[[bool], None] = lambda _: None,
    connect: Connect = connect,
    pauses: tuple[float, ...] = PAUSES,
) -> None:
    """Runs until it's cancelled. `on_state` is told whenever a connection opens or is lost."""
    failed = 0
    working: set[asyncio.Task[None]] = set()
    """What's being handled. It goes on when the connection changes."""
    while True:
        try:
            url = str((await web.call("apps.connections.open", app=True))["url"])
            async with connect(url) as socket:
                failed = 0
                on_state(True)
                await _read(socket, handle, working)
            log.info("Slack is changing the connection.")
            continue
        except SlackError as problem:
            why = str(problem)
        except (ConnectionClosed, InvalidHandshake, OSError, TimeoutError) as problem:
            why = type(problem).__name__
        on_state(False)
        pause = pauses[min(failed, len(pauses) - 1)]
        failed += 1
        log.warning("Slack can't be reached (%s). Trying again in %.0f seconds.", why, pause)
        await asyncio.sleep(pause)


async def _read(socket: Socket, handle: Handle, working: set[asyncio.Task[None]]) -> None:
    """Until Slack says it's closing this connection, or it's lost."""
    async for raw in socket:
        try:
            envelope = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(envelope, dict):
            continue
        kind = envelope.get("type")
        if kind == "disconnect":
            return
        if envelope_id := envelope.get("envelope_id"):
            await socket.send(json.dumps({"envelope_id": envelope_id}))
        if kind in ("events_api", "interactive") and isinstance(payload := envelope.get("payload"), dict):
            task = asyncio.create_task(_safely(handle, str(kind), payload))
            working.add(task)
            task.add_done_callback(working.discard)
    raise ConnectionClosed(None, None)


async def _safely(handle: Handle, kind: str, payload: dict[str, Any]) -> None:
    try:
        await handle(kind, payload)
    except Exception:
        log.exception("A Slack %s couldn't be handled.", kind)
