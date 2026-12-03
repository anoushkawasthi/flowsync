"""The short clips that say an answer is coming, such as "Ek second".

Each is made once for each voice and kept in the folder `voices/one-second/` of the data folder, so it can be played at
once and costs nothing more.
"""

import asyncio
import hashlib
import logging
import random
from collections.abc import AsyncGenerator, Callable, Sequence
from pathlib import Path

from ..places import data_folder
from .sarvam import NoVoice
from .script import for_the_voice
from .silence import without_silence

log = logging.getLogger(__name__)

type Say = Callable[[str], AsyncGenerator[bytes]]


class Clips:
    def __init__(self, voice: str, texts: Sequence[str]) -> None:
        """`voice` is everything that changes how it sounds."""
        self._folder = data_folder("voices", "one-second", voice)
        self._texts = texts
        self._ready: dict[str, bytes] = {}
        self._last: str | None = None

    async def make(self, say: Say) -> None:
        """Read the clips, and make those that aren't there. Without a voice it goes on without them."""
        for text in self._texts:
            path = self._path(text)
            try:
                if not path.exists():
                    samples = without_silence(b"".join([some async for some in say(for_the_voice(text))]))
                    partly = path.with_suffix(".part")
                    await asyncio.to_thread(partly.write_bytes, samples)
                    partly.rename(path)
                self._ready[text] = await asyncio.to_thread(path.read_bytes)
            except (NoVoice, OSError) as problem:
                log.warning("there's no clip for %r: %s", text, problem)

    def pick(self) -> tuple[str, bytes] | None:
        """One of them, and not the one before. If there's only one, that's every second time nothing."""
        others = [text for text in self._ready if text != self._last]
        self._last = random.choice(others) if others else None
        return (self._last, self._ready[self._last]) if self._last else None

    def _path(self, text: str) -> Path:
        return self._folder / f"{hashlib.sha256(text.encode()).hexdigest()[:16]}.pcm"
