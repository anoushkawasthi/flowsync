"""Where a meeting's sound comes from, and the one way it gets into the program.

A recording and a live microphone are both a `Source`, and `listen` treats them the same. So the parts after it can't
tell which one it is.
"""

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import aclosing
from typing import Protocol

from ..bus import Bus, Subscription
from ..contracts.events import Gap, Heard, PauseListening, SoundLost
from ..contracts.inside import SoundReached
from ..hearing.base import Hearing
from .clock import Piece
from .saver import Saver

SECOND = 1000


class Source(Protocol):
    """Something that sound comes from."""

    waits: bool
    """Whether it can wait until each piece has been heard. A file can, and a microphone can't."""

    def pieces(self) -> AsyncGenerator[Piece]:
        """The sound, with its times from a `SoundClock` that starts where the saved sound ends.

        Pieces may come late and then all at once. Their times only go up, and jump where sound was lost. It ends when
        there will be no more sound, and not when a connection drops.
        """
        ...


async def listen(source: Source, hearing: Hearing, saver: Saver, bus: Bus) -> None:
    """Take in a meeting's sound until it ends: save it, hear it, and publish what was heard.

    It publishes `SoundReached`, `SoundLost` and `Heard`. While listening is paused, sound is neither saved nor heard,
    and the time goes on. Saving never waits for the hearing, unless the source does.
    """
    waiting: asyncio.Queue[Piece | None] = asyncio.Queue()
    paused = False
    ended = False
    heard = saver.reached

    async def follow_pauses(pauses: Subscription[PauseListening]) -> None:
        nonlocal paused
        async for pause in pauses:
            paused = pause.on

    async def take_in() -> None:
        reached = told = saver.reached
        async with aclosing(source.pieces()) as pieces:
            async for piece in pieces:
                if piece.at > reached:
                    bus.publish(SoundLost(at=piece.at, gap=Gap(start=reached, end=piece.at)))
                reached = piece.end
                if paused:
                    saver.skip(piece.end)
                else:
                    saver.save(piece)
                    waiting.put_nowait(piece)
                if reached - told >= SECOND:
                    bus.publish(SoundReached(at=reached))
                    told = reached
                if source.waits:
                    await waiting.join()
        waiting.put_nowait(None)

    async def to_hear() -> AsyncIterator[Piece]:
        nonlocal ended, heard
        while (piece := await waiting.get()) is not None:
            heard = piece.end
            yield piece
            waiting.task_done()
        ended = True

    with bus.subscribe(PauseListening) as pauses:
        async with asyncio.TaskGroup() as group:
            following = group.create_task(follow_pauses(pauses))
            group.create_task(take_in())
            async with aclosing(hearing.hear(to_hear())) as lines:
                async for line in lines:
                    bus.publish(Heard(at=max(heard, line.end), line=line))
            if not ended:
                raise RuntimeError("the hearing stopped before the sound did")
            following.cancel()
