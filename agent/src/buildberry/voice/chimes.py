"""The two soft sounds around a conversation with the agent: one when it begins to listen, and one when it's over.

Each is two notes of a small bell. The first chime goes up, the second comes back down the same way.
"""

from functools import cache

import numpy as np

from ..contracts.sound import VOICE_RATE

type Wave = np.ndarray[tuple[int], np.dtype[np.float64]]

LOW, HIGH = 587.33, 880.0
"""The two notes, in Hz: a D and the A above it."""
SECOND_NOTE = 0.09
"""Seconds until the second note. The first one still sounds then."""
LENGTH = 0.42
RISE = 0.012
"""Seconds in which a note swells, so that it doesn't click."""
FADE = 0.1
"""Seconds in which what's left of the bell goes away at the end."""
OVERTONES = ((1, 1.0, 0.11), (2, 0.18, 0.06), (3, 0.05, 0.035))
"""Times the note's pitch, how loud, and the seconds in which it falls to about a third."""


@cache
def chime_in(loudness: float) -> bytes:
    return _chime((LOW, HIGH), loudness)


@cache
def chime_out(loudness: float) -> bytes:
    return _chime((HIGH, LOW), loudness)


def _chime(notes: tuple[float, float], loudness: float) -> bytes:
    """One channel, 16 bits a sample. `loudness` is its highest point, and 1 is as loud as it gets."""
    time = np.arange(round(LENGTH * VOICE_RATE)) / VOICE_RATE
    sound = _note(notes[0], time) + _note(notes[1], time - SECOND_NOTE)
    sound *= np.clip((LENGTH - time) / FADE, 0, 1) ** 2
    samples = sound / np.abs(sound).max() * loudness * 32767
    return bytes(samples.round().astype("<i2").tobytes())


def _note(pitch: float, time: Wave) -> Wave:
    since = np.maximum(time, 0)
    bell: Wave = np.zeros_like(since)
    for times, loud, fades in OVERTONES:
        bell += loud * np.exp(-since / fades) * np.sin(2 * np.pi * pitch * times * since)
    bell *= np.sin(np.pi / 2 * np.clip(since / RISE, 0, 1)) ** 2
    return bell
