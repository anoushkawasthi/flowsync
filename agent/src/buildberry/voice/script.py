"""Writes common Hindi words in Hindi script, for the voice alone.

Sarvam's voice says Hindi best when it's written that way: "Abhi" in English letters can come out as "bhi". English
words and names stay as they are, and so do words that are in both languages, such as "to" and "is": the voice knows
from the sentence which one is meant. Nothing that's written here is ever shown.
"""

import re
from functools import cache

from ..hearing.letters import SPELLING, EnglishLetters


def for_the_voice(text: str) -> str:
    return re.sub(r"[A-Za-z]+", lambda word: _in_hindi_script().get(word[0].lower(), word[0]), text)


@cache
def _in_hindi_script() -> dict[str, str]:
    english = {word.lower() for name in ("english.txt", "software.txt") for word in _first_words(name)}
    typed = EnglishLetters()
    found: dict[str, str] = {}
    for word in _first_words("by_hand.txt"):
        letters = typed(word).lower()
        if letters not in english and letters.isalpha():
            found.setdefault(letters, word)
    return found


def _first_words(name: str) -> list[str]:
    lines = (SPELLING / name).read_text(encoding="utf-8").splitlines()
    return [line.split()[0] for line in lines if line and not line.startswith("#")]
