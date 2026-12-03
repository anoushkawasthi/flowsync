"""Cuts off the silence that the voice service puts around what it says. Before an answer, people would wait for it."""

import numpy as np

from ..contracts.sound import VOICE_RATE

LOUD = 300
"""Of 32,767. The service's silence is nearly 0."""
KEPT_MS = 20
"""What stays before the first sound and after the last."""

_KEPT = KEPT_MS * VOICE_RATE // 1000 * 2


def start_of_sound(samples: bytes) -> int | None:
    """Where to begin, in bytes. None if it's silent."""
    loud = _loud(samples)
    return max(int(loud[0]) * 2 - _KEPT, 0) if len(loud) else None


def without_silence(samples: bytes) -> bytes:
    loud = _loud(samples)
    if not len(loud):
        return b""
    return samples[max(int(loud[0]) * 2 - _KEPT, 0) : (int(loud[-1]) + 1) * 2 + _KEPT]


def _loud(samples: bytes) -> np.ndarray[tuple[int], np.dtype[np.intp]]:
    return np.flatnonzero(np.abs(np.frombuffer(samples[: len(samples) // 2 * 2], np.int16).astype(np.int32)) > LOUD)
