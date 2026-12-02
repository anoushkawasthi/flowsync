"""How well a service heard a meeting whose right text is known.

Words are compared by how they sound, so it doesn't matter which letters a word is in or how its Hindi is spelled.
"""

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import accumulate
from statistics import median, quantiles

from rapidfuzz.distance import Levenshtein

from ..contracts.events import Line
from .letters import EnglishLetters

TURNING = ("nahi", "nahin", "na", "mat", "mana", "not", "no", "don't", "never", "but", "lekin", "reject", "ruko")
"""Small words that turn a sentence round when they're missed."""

_NUMBERS = {"1000": "thousand", "100": "hundred"}
_LETTERS = EnglishLetters()


@dataclass(frozen=True, slots=True)
class Said:
    """One thing that was really said."""

    speaker: str
    text: str
    times: tuple[int, int] | None = None
    """When it started and ended, in milliseconds, if that's known."""


@dataclass(frozen=True, slots=True)
class Update:
    """A line as it was at one moment."""

    at: int
    """When it came, in milliseconds since the sound began."""
    line: Line


@dataclass(frozen=True, slots=True)
class Count:
    right: int
    of: int
    wrong: tuple[str, ...]
    """What was said and what was heard in its place."""

    def __str__(self) -> str:
        share = f" ({100 * self.right / self.of:.0f}%)" if self.of else ""
        return f"{self.right} of {self.of}{share}" + (f": {'; '.join(self.wrong)}" if self.wrong else "")


@dataclass(frozen=True, slots=True)
class Delay:
    """Milliseconds, for half of them and for nine out of ten."""

    half: int
    most: int

    def __str__(self) -> str:
        return f"{self.half / 1000:.1f} s for half of them, {self.most / 1000:.1f} s for nine out of ten"


@dataclass(frozen=True, slots=True)
class Score:
    all_words: Count
    technical: Count
    turning: Count
    """Words like "nahi"."""
    speakers: Count | None
    """The words that were given to the right person. None if the service can't tell voices apart."""
    shown: Delay
    """From a word to its place in the live text."""
    settled: Delay
    """From the last word of a line to the moment it doesn't change any more."""


def by_sound(word: str) -> str:
    """The same for every way of writing a word: "नहीं", "nahin" and "nahi", or "वो", "vo" and "woh"."""
    word = _NUMBERS.get(word.replace(",", ""), word)
    word = re.sub(r"[^\w']|_", "", _LETTERS(unicodedata.normalize("NFC", word)).lower())
    for spelled, sound in (("ph", "f"), ("w", "v"), ("z", "j"), ("ee", "i"), ("oo", "u"), ("aa", "a"), ("ei", "e")):
        word = word.replace(spelled, sound)
    word = re.sub(r"(.)\1", r"\1", word)
    word = re.sub(r"(?<=[aeo])h$", "", word)
    return re.sub(r"(?<=[aeiou])n$", "", word) if word in ("men", "nahin") else word


def words_in(text: str) -> list[str]:
    return re.findall(r"[\wऀ-ॿ]+(?:[.,'’_][\wऀ-ॿ]+)*", text)


def _word_ends(words: Sequence[str], start: int, end: int) -> list[int]:
    """When each word of a line ended, worked out from its place: longer words are taken to last longer."""
    lengths = list(accumulate(map(len, words)))
    return [start + (end - start) * length // lengths[-1] for length in lengths]


def score(said: Sequence[Said], technical: Iterable[str], updates: Sequence[Update]) -> Score:
    """The delays count from when a word was really said, if `said` has times. If not, the service's own times are used,
    and one that counts the silence after a line as part of it then looks faster than it is.
    """
    heard = sorted({one.line.id: one.line for one in updates if one.line.settled}.values(), key=lambda line: line.start)
    right_words = [(word, one.speaker) for one in said for word in words_in(one.text)]
    heard_words = [(word, line.speaker) for line in heard for word in words_in(line.text)]
    right_keys = [by_sound(word) for word, _ in right_words]
    heard_keys = [by_sound(word) for word, _ in heard_words]
    pairs: list[tuple[int, int]] = []
    instead: dict[int, str] = {}
    """What was heard where this word was said."""
    for step in Levenshtein.opcodes(right_keys, heard_keys):
        there = range(step.src_start, step.src_end)
        if step.tag == "equal":
            pairs += zip(there, range(step.dest_start, step.dest_end), strict=True)
        else:
            found = " ".join(word for word, _ in heard_words[step.dest_start : step.dest_end])
            instead |= dict.fromkeys(there, found or "nothing")

    def count(keys: set[str] | None) -> Count:
        places = [place for place, key in enumerate(right_keys) if keys is None or key in keys]
        wrong = [f"{right_words[place][0]} → {instead[place]}" for place in places if place in instead]
        return Count(len(places) - len(wrong), len(places), () if keys is None else tuple(wrong))

    ended: dict[int, int] = {}
    """When a heard word ended, by its place."""
    if all(one.times for one in said):
        ends = [at for one in said if one.times for at in _word_ends(words_in(one.text), *one.times)]
        ended = {place: ends[right] for right, place in pairs}
    else:
        ends = [at for line in heard for at in _word_ends(words_in(line.text), line.start, line.end)]
        ended = dict(enumerate(ends))
    shown, settled = _delays(heard, updates, ended)

    return Score(
        all_words=count(None),
        technical=count({by_sound(word) for term in technical for word in words_in(term)}),
        turning=count({by_sound(word) for word in TURNING}),
        speakers=_speakers([(right_words[right][1], heard_words[place][1]) for right, place in pairs]),
        shown=_delay(shown),
        settled=_delay(settled),
    )


def _speakers(pairs: list[tuple[str, str | None]]) -> Count | None:
    """A voice counts as the person who said most of what it's given."""
    if all(voice is None for _, voice in pairs):
        return None
    by_voice: dict[str | None, Counter[str]] = {}
    for person, voice in pairs:
        by_voice.setdefault(voice, Counter())[person] += 1
    right = sum(max(people.values()) for people in by_voice.values())
    return Count(right, len(pairs), ())


def _delays(heard: Sequence[Line], updates: Sequence[Update], ended: dict[int, int]) -> tuple[list[int], list[int]]:
    """From the end of each word to the first time that its line had so many words, and to the last time it changed."""
    shown: list[int] = []
    settled: list[int] = []
    first = 0
    for line in heard:
        mine = [(update.at, len(words_in(update.line.text))) for update in updates if update.line.id == line.id]
        count = len(words_in(line.text))
        last_end = None
        for number in range(count):
            if (end := ended.get(first + number)) is not None:
                shown.append(max(next(at for at, words in mine if words > number) - end, 0))
                last_end = end
        if last_end is not None:
            settled.append(max(mine[-1][0] - last_end, 0))
        first += count
    return shown, settled


def _delay(delays: list[int]) -> Delay:
    if len(delays) < 2:
        return Delay(*(delays * 2 or (0, 0)))
    return Delay(round(median(delays)), round(quantiles(delays, n=10)[-1]))
