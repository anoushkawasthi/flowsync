"""Cuts off the silence that the voice service puts before what it says. Before an answer, people would wait for it."""

import numpy as np

from ..contracts.sound import VOICE_RATE

LOUD = 300
"""Of 32,767. The service's silence is nearly 0."""
KEPT_MS = 20
"""What stays before the first sound."""

_KEPT = KEPT_MS * VOICE_RATE // 1000 * 2


def start_of_sound(samples: bytes) -> int | None:
    """Where to begin, in bytes. None if it's silent."""
    heights = np.abs(np.frombuffer(samples[: len(samples) // 2 * 2], np.int16).astype(np.int32))
    loud = np.flatnonzero(heights > LOUD)
    return max(int(loud[0]) * 2 - _KEPT, 0) if len(loud) else None
