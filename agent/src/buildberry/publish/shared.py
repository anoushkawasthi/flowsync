"""From a decision record to its file in the project's repo.

Only the shared half goes into the file, and each of its texts is gone through once more on the way. What's taken out:

- the names that people gave in the team's meetings: whole ones, first names and surnames, in any capitals or accents
- email addresses
- the words the decision was made with, wherever they're a whole phrase. Only the title may say the same as they do,
  because without it there'd be no decision to save

Other people's names can't be known here. Whoever writes the record is told to leave them out.
"""

import json
import re
import unicodedata
from collections.abc import Iterable
from typing import Any

from ..claude import find_quote
from ..contracts.decision import DecisionRecord, SharedDecision

A_PERSON = "a teammate"

QUOTE_WORDS = 5
"""Fewer words than this can be in a sentence by chance, such as "a hundred requests per minute"."""

_NOT_A_NAME = {"the", "team", "speaker", "guest", "mrs", "miss", "sir", "prof", "professor"}
"""What may stand before a name, or in place of one."""

_LETTER = r"[^\W\d_]"
_ACCENTS = "[\u0300-\u036f]*"
_EMAIL = re.compile(r"[\w.+-]+@(?:[\w-]+\.)+[^\W\d_]{2,}(?!\w)")
_NO_TEXT = {"id", "status", "kind", "comparison", "decided_at", "meeting_id"}
_IDS = {"replaces", "replaced_by", "depends_on", "conflicts_with"}


class People:
    """The names to take out."""

    def __init__(self, names: Iterable[str]) -> None:
        parts = sorted({part for name in names for part in _parts(name)}, key=lambda part: (-len(part), part))
        spellings = "|".join(map(_spelling, parts))
        self._pattern = re.compile(rf"@?(?<!{_LETTER})(?:{spellings})(?!{_LETTER})", re.IGNORECASE) if parts else None
        self._in_ids = [f"-{words}-" for part in parts if (words := _as_in_an_id(part))]

    def are_in(self, text: str) -> bool:
        return bool(self._pattern and self._pattern.search(unicodedata.normalize("NFKD", text)))

    def are_in_id(self, name: str) -> bool:
        return any(words in f"-{name}-" for words in self._in_ids)

    def out_of(self, text: str) -> str:
        text = self._replace(_EMAIL, unicodedata.normalize("NFD", text))
        if self._pattern:
            text = self._replace(self._pattern, text)
            if self.are_in(text):  # written in letters that only look different, such as those of twice the width
                text = self._replace(self._pattern, unicodedata.normalize("NFKD", text))
        return unicodedata.normalize("NFC", text)

    @staticmethod
    def _replace(pattern: re.Pattern[str], text: str) -> str:
        def person(found: re.Match[str]) -> str:
            before = text[: found.start()].rstrip()
            return A_PERSON.capitalize() if not before or before[-1] in ".!?" else A_PERSON

        return pattern.sub(person, text)


def _parts(name: str) -> set[str]:
    """A name as a whole, its first word, and its other words if they're written as names are."""
    name = _tidy(name)
    words = re.findall(rf"{_LETTER}(?:{_LETTER}|[\u0300-\u036f])+", re.sub(r"[(\[].*", "", name))
    parts = {word for place, word in enumerate(words) if len(word) > 2 and (place == 0 or word[0].isupper())}
    parts = {word for word in parts if word.casefold() not in _NOT_A_NAME}
    return parts | ({name} if sum(map(str.isalpha, name)) > 1 else set())


def _spelling(name: str) -> str:
    """A pattern for the name with any accents or none, also with its words written together."""
    letters = re.sub(_ACCENTS, "", unicodedata.normalize("NFKD", name))
    return r"[\s_.-]*".join("".join(re.escape(letter) + _ACCENTS for letter in word) for word in letters.split())


def _as_in_an_id(text: str) -> str:
    letters = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", letters).strip("-")


def _tidy(text: str) -> str:
    """One line, without characters that can't be seen."""
    seen = (" " if unicodedata.category(one) == "Cc" else one for one in text if unicodedata.category(one) != "Cf")
    return " ".join("".join(seen).split())


def people_named(record: DecisionRecord) -> set[str]:
    """The names in the private half."""
    private = record.private
    names = {private.owner, private.confirmed_by, private.moment and private.moment.speaker}
    return {name for name in names if name}


def for_the_repo(record: DecisionRecord, people: People) -> SharedDecision:
    """The shared half with nothing private left in it. Its ID and the ones it links to stay as they are."""
    said = _tidy(record.private.moment.words) if record.private.moment else ""
    if len(said.split()) < QUOTE_WORDS:
        said = ""

    def clean(text: str, quote: str = said) -> str:
        text = _tidy(text)
        return "" if quote and find_quote(quote, text) else people.out_of(text)

    def clean_all(value: Any, name: str = "") -> Any:
        if name in _NO_TEXT | _IDS or not isinstance(value, dict | list | str):
            return value
        if isinstance(value, dict):
            return {key: clean_all(one, key) for key, one in value.items()}
        if isinstance(value, list):
            return [one for one in (clean_all(one, name) for one in value) if one]
        return clean(value)

    values = record.shared.model_dump(mode="json")
    title = clean(values["title"], quote="") or "Untitled"
    cleaned = clean_all(values)
    cleaned |= {"title": title, "choice": cleaned["choice"] or title}
    cleaned["rejected"] = [one for one in cleaned["rejected"] if one["option"]]
    cleaned["conditions"] = [_still_checked(one) for one in cleaned["conditions"] if one["text"]]
    cleaned["covers"]["files"] = [path for path in values["covers"]["files"] if not people.are_in(path)]
    if values["meeting_id"] and people.are_in_id(values["meeting_id"]):
        cleaned["meeting_id"] = None
    return SharedDecision.model_validate_json(json.dumps(cleaned))


def _still_checked(condition: dict[str, Any]) -> dict[str, Any]:
    """The condition, for a person only if what a computer would look at is gone."""
    check = condition["check"]
    return condition | {"check": check if check and all(one != "" for one in check.values()) else None}


def ids_in(shared: SharedDecision) -> set[str]:
    """The decision's own ID and those it links to."""
    linked = {*shared.replaces, *shared.depends_on, *shared.conflicts_with}
    return {shared.id, *linked, *([shared.replaced_by] if shared.replaced_by else [])}
