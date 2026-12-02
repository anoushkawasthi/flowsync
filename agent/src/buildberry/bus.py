"""How parts of the program talk to each other without importing each other.

A part publishes a message and doesn't know who reads it. Another subscribes to the kinds it wants:

    with bus.subscribe(Heard, MeetingEnded) as messages:
        async for message in messages:
            ...

Messages are the patterns in `contracts/events.py` and `contracts/inside.py`. Everyone gets the same ones in the same
order. They can't be changed, so they're shared and never copied.
"""

import asyncio
import logging
from types import TracebackType
from typing import Any, Self

from .contracts.base import Pattern

log = logging.getLogger(__name__)

SLOW = 1000
"""A subscriber this many messages behind is named in the log."""


class Subscription[M: Pattern]:
    """The messages one subscriber still has to read. It gets every message published since it was made."""

    def __init__(self, bus: "Bus", kinds: tuple[type[M], ...]) -> None:
        self._bus = bus
        self._kinds = kinds
        self._waiting: asyncio.Queue[M | None] = asyncio.Queue()

    def _offer(self, message: Pattern) -> None:
        if isinstance(message, self._kinds):
            self._waiting.put_nowait(message)
            if self._waiting.qsize() % SLOW == 0:
                kinds = ", ".join(kind.__name__ for kind in self._kinds)
                log.warning("a subscriber to %s is %d messages behind", kinds, self._waiting.qsize())

    def _end(self) -> None:
        self._waiting.put_nowait(None)

    def __aiter__(self) -> Self:
        return self

    async def __anext__(self) -> M:
        message = await self._waiting.get()
        if message is None:
            self._end()  # so that whoever else is waiting, or asks again, stops too
            raise StopAsyncIteration
        return message

    def close(self) -> None:
        """Get no more messages. The ones already waiting can still be read."""
        self._bus._forget(self)
        self._end()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        self.close()


class Bus:
    """Carries messages between the parts. It belongs to one event loop: don't use it from another thread."""

    def __init__(self) -> None:
        self._subscriptions: list[Subscription[Any]] = []
        self._closed = False

    def subscribe[M: Pattern](self, *kinds: type[M]) -> Subscription[M]:
        """Start collecting messages of these kinds at once, even before the first one is read."""
        if not kinds:
            raise ValueError("name at least one kind of message")
        subscription = Subscription(self, kinds)
        if self._closed:
            subscription._end()
        else:
            self._subscriptions.append(subscription)
        return subscription

    def publish(self, message: Pattern) -> None:
        """Hand a message to everyone who subscribed to its kind. Never waits for them."""
        if self._closed:
            raise RuntimeError("the bus is closed")
        for subscription in self._subscriptions:
            subscription._offer(message)

    def close(self) -> None:
        """End every subscription, after what it still has to read."""
        self._closed = True
        for subscription in self._subscriptions:
            subscription._end()
        self._subscriptions.clear()

    def _forget(self, subscription: Subscription[Any]) -> None:
        if subscription in self._subscriptions:
            self._subscriptions.remove(subscription)
