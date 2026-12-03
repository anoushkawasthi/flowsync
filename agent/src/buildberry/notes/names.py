"""Takes people's names out of a decision, for its record and again for its file in the project's repo.

What's taken out: the names that people gave in the team's meetings, as a whole, first names and surnames, in any
capitals or accents, and email addresses.

Some names are ordinary words too. Those are only taken out where they're written as a name:

- "Will" inside a sentence, and "@will" or "will's" anywhere
- "Will" at the start of one, unless the next word shows that it's no name: "Will sends it", but not "Will the job run?"
- "asha", which is Hindi for "hope", as a part of `asha_queue`, and alone if it's in a title

The words are in `names.toml`. An ID has only small letters, so every word that may be a name is taken out of it.
"""

import re
import tomllib
import unicodedata
from collections.abc import Iterable
from pathlib import Path

from .words import as_in_an_id

A_PERSON = "a teammate"

_WORDS = {
    name: frozenset(words.split())
    for name, words in tomllib.loads(Path(__file__).with_suffix(".toml").read_text(encoding="utf-8")).items()
}

_NOT_AFTER_A_NAME = re.compile(
    r"\s+(?:the|an?|all|any|both|each|every|this|that|these|those|its?|be|not|there|we|you|they|he|she|I|our|your|their)\b"
)
"""What follows "Will" or "Mark" at the start of a sentence when it's a question or an order."""

_BEFORE_AN_ORDER = ".!?:;([\"'“‘–—"

_LETTER = r"[^\W\d_]"
_ACCENTS = "[\u0300-\u036f]*"
_EMAIL = re.compile(r"[\w.+-]+@(?:[\w-]+\.)+[^\W\d_]{2,}(?!\w)")


class People:
    """The names to take out."""

    def __init__(self, names: Iterable[str]) -> None:
        parts = sorted({part for name in names for part in _parts(name)}, key=lambda part: (-len(part), part))
        spellings = "|".join(map(_spelling, parts))
        self._pattern = re.compile(rf"@?(?<!{_LETTER})(?:{spellings})(?!{_LETTER})", re.IGNORECASE) if parts else None
        self._in_ids = [f"-{words}-" for part in parts if (words := as_in_an_id(part))]

    def are_in(self, text: str, *, in_doubt: bool = False) -> bool:
        found = self._pattern.finditer(unicodedata.normalize("NFKD", text)) if self._pattern else ()
        return any(_is_a_name(one, in_doubt=in_doubt) for one in found)

    def are_in_id(self, name: str) -> bool:
        return any(words in f"-{name}-" for words in self._in_ids)

    def out_of(self, text: str, *, in_doubt: bool = False) -> str:
        """The text without names. `in_doubt` says what to do with a small word that may be one, as in a title."""

        def person(found: re.Match[str]) -> str:
            if found.re is not _EMAIL and not _is_a_name(found, in_doubt=in_doubt):
                return found[0]
            return A_PERSON.capitalize() if _starts_a_sentence(found) else A_PERSON

        text = _EMAIL.sub(person, unicodedata.normalize("NFD", text))
        if self._pattern:
            text = self._pattern.sub(person, text)
            if self.are_in(text, in_doubt=in_doubt):  # in letters that only look different, such as wide ones
                text = self._pattern.sub(person, unicodedata.normalize("NFKD", text))
        return unicodedata.normalize("NFC", text)

    def out_of_id(self, text: str) -> str:
        """The text as it's written in an ID, without any word that may be a name."""
        name = f"-{as_in_an_id(text)}-"
        while found := next((words for words in self._in_ids if words in name), None):
            name = name.replace(found, "-")
        return name.strip("-")


def _is_a_name(found: re.Match[str], *, in_doubt: bool) -> bool:
    """Whether a word that's spelled like a name is one here."""
    word = as_in_an_id(found[0])
    in_english = word in _WORDS["english"] or len(word) == 2
    if not in_english and word not in _WORDS["hindi"]:
        return True
    before, after = found.string[: found.start()], found.string[found.end() :]
    if found[0].startswith("@") or re.match(r"['’]s(?!\w)", after):
        return True
    if found[0][0].isupper():
        return not (in_english and _starts_a_sentence(found, _BEFORE_AN_ORDER) and _NOT_AFTER_A_NAME.match(after))
    if in_english:
        return False
    return in_doubt or re.search(r"[\w/-]$", before) is not None or re.match(r"[\w/-]", after) is not None


def _starts_a_sentence(found: re.Match[str], after: str = ".!?") -> bool:
    before = found.string[: found.start()].rstrip()
    return not before or before[-1] in after


def _parts(name: str) -> set[str]:
    """A name as a whole and its words, without small ones that aren't written as names are, such as "van"."""
    name = tidy(name)
    words = re.findall(rf"{_LETTER}(?:{_LETTER}|[\u0300-\u036f])+", re.sub(r"[(\[].*", "", name))
    parts = {
        word
        for place, word in enumerate(words)
        if (place == 0 or word[0].isupper() or name.islower()) and (len(word) > 2 or word.istitle())
    }
    parts = {word for word in parts if word.casefold() not in _WORDS["not_names"]}
    return parts | ({name} if sum(map(str.isalpha, name)) > 1 else set())


def _spelling(name: str) -> str:
    """A pattern for the name with any accents or none, also with its words written together."""
    letters = re.sub(_ACCENTS, "", unicodedata.normalize("NFKD", name))
    return r"[\s_.-]*".join("".join(re.escape(letter) + _ACCENTS for letter in word) for word in letters.split())


def tidy(text: str) -> str:
    """One line, without characters that can't be seen."""
    seen = (" " if unicodedata.category(one) == "Cc" else one for one in text if unicodedata.category(one) != "Cf")
    return " ".join("".join(seen).split())
