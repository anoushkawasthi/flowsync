"""Writes what a speech service returns in English letters, the way people type Hindi-English.

"हाँ, वो करना ज़रूरी है" becomes "Haan, woh karna zaroori hai", and an English word in Hindi script gets its English
spelling back: "डेटाबेस" becomes "database". A word is looked up in this order:

1. The special words of the meeting, by how they sound, so "पोस्टग्रेस" and "Postgress" both become "Postgres".
2. `spelling/by_hand.txt`: common Hindi words, and English ones that sound unlike their spelling.
3. Letters that are read out: "एपीआई" is "API".
4. `spelling/english.txt`: the common English words with how they're said.
5. Anything else is taken to be Hindi and is spelled by rule.

Two words are compared by their consonants, which have to be the same, and then by how far apart their vowels are.
"""

import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from functools import cache, lru_cache
from itertools import product
from pathlib import Path

SPELLING = Path(__file__).parent / "spelling"

HINDI = "ऀ-ॣ॰-ॿ‌‍"
"""The letters and signs of Hindi script, without its full stop and digits."""

_WORD = re.compile(rf"[{HINDI}]+|[A-Za-z]+(?:['’][A-Za-z]+)?")
_DIGITS = str.maketrans("०१२३४५६७८९॥", "0123456789।")


class EnglishLetters:
    """Turns text into English letters, for a meeting where these words are expected."""

    def __init__(self, expected: Iterable[str] = ()) -> None:
        phrases = sorted(dict.fromkeys(expected), key=len, reverse=True)
        self._phrases = [(re.compile(rf"(?<!\w){re.escape(one)}(?!\w)", re.I), one) for one in phrases if " " in one]
        words = [word for phrase in phrases for word in _parts(phrase)]
        self._exact = {
            word.lower(): word for word in words if word.lower() not in _english().everyday or not word.islower()
        }
        self._expected = defaultdict[str, list[tuple[str, Sounds]]](list)
        for word in self._exact.values():
            for sounds in _sounds_of_name(word):
                self._expected[sounds.skeleton].append((word, sounds))
        self._one = lru_cache(maxsize=4096)(self._look_up)

    def __call__(self, text: str) -> str:
        text = unicodedata.normalize("NFC", text).translate(_DIGITS)
        in_hindi_script = re.search(rf"[{HINDI}।]", text) is not None
        text = _WORD.sub(lambda word: self._one(word[0]), text).replace("।", ".")
        text = _PER.sub("per", text)
        for pattern, phrase in self._phrases:
            text = pattern.sub(lambda _, phrase=phrase: phrase, text)  # type: ignore[misc]
        return _with_capitals(text) if in_hindi_script else text

    def _look_up(self, word: str) -> str:
        return self._from_hindi_script(word) if re.match(f"[{HINDI}]", word) else self._from_english_letters(word)

    def _from_hindi_script(self, word: str) -> str:
        sounds = _sounds_of_hindi(word)
        special_apart, special = self._special(sounds)
        if known := _by_hand().get(_plain(word)) or _read_out(word):
            return special if special_apart <= 0.1 else known
        english_apart, english = _as_english(word, sounds)
        if special_apart <= min(0.5, english_apart):
            return special
        return english or _by_rule(word)

    def _from_english_letters(self, word: str) -> str:
        """As it is, unless it's a special word that was heard nearly right."""
        small = word.lower()
        special = self._exact.get(small)
        if special and (small not in _english().everyday or not word.islower()):
            return special
        if small in _english().known or small in _spellings() or word.isupper() or len(word) < 4:
            return _TYPED.get(word, word)
        apart, special = self._special(_sounds_of_spelling(word))
        return special if apart <= 0.3 else word

    def _special(self, sounds: "Sounds") -> tuple[float, str]:
        """The special word that sounds most like it, and how far apart the two are."""
        found = [
            (sounds.apart(its) + (0 if sounds.consonants == its.consonants else 0.1), word)
            for word, its in self._expected.get(sounds.skeleton, ())
        ]
        return min(found, default=(1.0, ""))


_PER = re.compile(r"\bpar(?= (?:second|minute|hour|day|week|month|year|user|request)\b)")
"""In Hindi script "per" looks like "par", which means "on"."""
_TYPED = {"vo": "woh", "Vo": "Woh", "ye": "yeh", "Ye": "Yeh"}
"""Two small words that are typed in more than one way."""


def _parts(phrase: str) -> Iterator[str]:
    """The word itself, and of several words those that aren't everyday English."""
    words = re.findall(r"[A-Za-z]+", phrase)
    if re.fullmatch(r"[A-Za-z]+", phrase):
        yield phrase
    elif " " in phrase:
        yield from (word for word in words if len(word) > 2 and word.lower() not in _english().known)


def _with_capitals(text: str) -> str:
    """With a capital at the start of each sentence, which Hindi script doesn't have."""
    return re.sub(r"(^|[.?!]\s+)([a-z])", lambda start: start[1] + start[2].upper(), text)


def _plain(word: str) -> str:
    """Without the dots and signs that are often left out, so "ज़रूरी" and "जरूरी" are one word."""
    return re.sub("[‌‍]", "", unicodedata.normalize("NFC", word)).replace("ँ", "ं").replace("़", "")


# How a word sounds


@dataclass(frozen=True, slots=True)
class Sounds:
    """A word as consonants, and the vowels before, between and after them."""

    consonants: str
    vowels: tuple[tuple[str, ...], ...]
    """One more than there are consonants. Each can be said in these ways, the best first. `""` is no vowel."""

    @property
    def skeleton(self) -> str:
        """The consonants without the two kinds of `t` and `d`, for names that may be written with either."""
        return self.consonants.replace("T", "t").replace("D", "d")

    def apart(self, other: "Sounds") -> float:
        """How different the vowels are, from 0 to about 1. The consonants have to be the same."""
        pairs = list(zip(self.vowels, other.vowels, strict=True))
        there = sum(1 for mine, its in pairs if mine[0] or its[0])
        apart = sum(_vowels_apart(mine, its) for mine, its in pairs)
        # A vowel that only one of them begins or ends with makes them two words.
        apart += sum(0.6 for mine, its in (pairs[0], pairs[-1]) if bool(mine[0]) != bool(its[0]))
        return apart / max(there, 1)


_NEAR = {
    frozenset(pair): apart
    for pair, apart in {
        ("a", "A"): 0.5, ("a", "Q"): 0.6, ("a", "E"): 0.6, ("a", "i"): 0.8, ("a", "e"): 0.8, ("a", "u"): 0.8,
        ("A", "Q"): 0.3, ("A", "E"): 0.6, ("A", "O"): 0.8,
        ("o", "Q"): 0.3, ("o", "O"): 0.2, ("O", "Q"): 0.2, ("o", "u"): 0.6,
        ("e", "E"): 0.3, ("e", "i"): 0.6,
    }.items()
}  # fmt: skip


def _vowels_apart(mine: tuple[str, ...], its: tuple[str, ...]) -> float:
    return min(
        _run_apart(one, other) + 0.1 * (my_place or its_place > 0)
        for (my_place, one), (its_place, other) in product(enumerate(mine), enumerate(its))
    )


@cache
def _run_apart(one: str, other: str) -> float:
    """How many vowels have to change to make one run of them into the other. Near ones count less."""
    if one == other:
        return 0
    if not one or not other:
        left = one or other
        return 0.4 if left == "a" else len(left)  # a short `a` is often written but not said
    return min(
        _run_apart(one[1:], other[1:]) + (0 if one[0] == other[0] else _NEAR.get(frozenset((one[0], other[0])), 1)),
        _run_apart(one[1:], other) + 0.5,
        _run_apart(one, other[1:]) + 0.5,
    )


def _put_together(parts: Iterable[tuple[str, tuple[str, ...]]]) -> Sounds:
    """`parts` are consonants and vowels in order, each with the other one empty."""
    consonants = ""
    vowels: list[tuple[str, ...]] = [("",)]
    for consonant, vowel in parts:
        if not consonant:
            vowels[-1] = tuple(dict.fromkeys(before + after for before, after in product(vowels[-1], vowel)))
        elif consonants.endswith(consonant) and vowels[-1] == ("",):
            pass  # said twice without a vowel between them, so it's one
        else:
            consonants += consonant
            vowels.append(("",))
    return Sounds(consonants, tuple(vowels))


# Hindi script

_CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "ch", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "f", "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r", "ल": "l", "ळ": "l", "व": "w",
    "श": "sh", "ष": "sh", "स": "s", "ह": "h",
}  # fmt: skip
_WITH_DOT = {"ज": "z"}
_SAME_SOUND = {"kh": "k", "gh": "g", "ch": "C", "jh": "j", "z": "j", "bh": "b", "sh": "S", "w": "v"}
"""What counts as one consonant when words are compared."""
_SOFT = {"त": "T", "थ": "T", "द": "D", "ध": "D"}
"""English words in Hindi script have these only for `th`. Their `t` and `d` are "ट" and "ड"."""
_HINDI_ONLY = re.compile("[खघङछझञठढणधभषृऋः]|ड\u093c|ढ\u093c")
"""Never in an English word."""

_VOWELS = {
    "अ": "a", "आ": "A", "ा": "A", "इ": "i", "ि": "i", "ई": "I", "ी": "I", "उ": "u", "ु": "u", "ऊ": "U", "ू": "U",
    "ए": "e", "े": "e", "ऐ": "E", "ै": "E", "ओ": "o", "ो": "o", "औ": "O", "ौ": "O", "ऑ": "Q", "ॉ": "Q",
    "ऍ": "E", "ॅ": "E", "ऎ": "e", "ॆ": "e", "ऒ": "o", "ॊ": "o",
}  # fmt: skip
_VOWEL_SIGNS = {"ा", "ि", "ी", "ु", "ू", "े", "ै", "ो", "ौ", "ॉ", "ॅ", "ॆ", "ॊ", "ृ", "्"}
"""What can be on a consonant in place of its `a`. The last one says that it has no vowel."""
_NASAL = "ंँ"


@dataclass(slots=True)
class _Letter:
    """One consonant or one vowel of a word in Hindi script."""

    consonant: str = ""
    sound: str = ""
    """What the consonant counts as when words are compared."""
    vowel: str = ""
    unwritten: bool = False
    """It's the `a` that every consonant has when no other vowel is written."""


def _letters(word: str) -> list[_Letter]:
    """The word's sounds in order. A nasal sign is the letter `N`."""
    letters: list[_Letter] = []
    word = unicodedata.normalize("NFC", word)
    for place, sign in enumerate(word):
        after = word[place + 1 : place + 2]
        if sign in _CONSONANTS:
            dotted = after == "़"
            consonant = _WITH_DOT.get(sign, _CONSONANTS[sign]) if dotted else _CONSONANTS[sign]
            sound = _SOFT.get(sign) or {"th": "t", "dh": "d"}.get(consonant) or _SAME_SOUND.get(consonant, consonant)
            letters.append(_Letter(consonant, sound))
            if dotted:
                after = word[place + 2 : place + 3]
            if after not in _VOWEL_SIGNS:
                letters.append(_Letter(vowel="a", unwritten=True))
        elif sign in _VOWELS:
            letters.append(_Letter(vowel=_VOWELS[sign]))
        elif sign in "ऋृ":
            letters += [_Letter("r", "r"), _Letter(vowel="i")]
        elif sign in _NASAL:
            letters.append(_Letter("N", "n"))
        elif sign == "ः":
            letters.append(_Letter("h", "h"))
    return letters


def _sounds_of_hindi(word: str) -> Sounds:
    letters = _letters(word)
    if letters and letters[-1].unwritten and len(letters) > 2:
        letters.pop()
    parts: list[tuple[str, tuple[str, ...]]] = []
    for place, letter in enumerate(letters):
        before, after = (letters[at] if 0 <= at < len(letters) else _Letter() for at in (place - 1, place + 1))
        if letter.vowel:
            vowel = letter.vowel.replace("I", "i").replace("U", "u")
            parts.append(("", (vowel, "") if letter.unwritten and place < len(letters) - 1 else (vowel,)))
        elif letter.consonant == "N":
            parts.append(("m" if after.consonant in ("p", "f", "b", "bh") else "n", ("",)))
        elif letter.consonant == "y" and before.vowel and not before.unwritten:
            if before.vowel not in ("i", "I"):
                parts.append(("", ("i",)))  # "फायर" is said like "फाइर"
        elif letter.consonant == "h" and before.consonant == "w":
            pass  # "व्हाट"
        else:
            parts.append((letter.sound, ("",)))
    sounds = _put_together(parts)
    # "वेयर" is one long vowel.
    return Sounds(sounds.consonants, tuple(tuple(way.replace("eia", "e") for way in ways) for ways in sounds.vowels))


# English

_ENGLISH_CONSONANTS = {
    "B": "b", "CH": "C", "D": "d", "DH": "D", "F": "f", "G": "g", "HH": "h", "JH": "j", "K": "k", "L": "l", "M": "m",
    "N": "n", "P": "p", "R": "r", "S": "s", "SH": "S", "T": "t", "TH": "T", "V": "v", "W": "v", "Y": "y", "Z": "j",
    "ZH": "j",
}  # fmt: skip
_ENGLISH_VOWELS = {
    "AA": ("Q", "A"), "AE": ("E", "e", "A"), "AH": ("a",), "AO": ("Q", "o"), "AW": ("Au",), "AY": ("Ai",), "EH": ("e",),
    "EY": ("e", "ei"), "IH": ("i",), "IY": ("i",), "OW": ("o",), "OY": ("Qi", "oi"), "UH": ("u",), "UW": ("u",),
}  # fmt: skip
_WEAK = ("a", "i", "e", "u", "A", "o", "Q")
"""A vowel that English barely says is written as it's spelled, so it can be any of these."""


def _sounds_of_english(said: list[str]) -> Iterator[Sounds]:
    """From the sounds that `english.txt` names. An `s` that's said like a `z` can be written either way."""
    parts: list[tuple[str, tuple[str, ...]]] = []
    for place, sound in enumerate(said):
        after = said[place + 1] if place + 1 < len(said) else ""
        weak = sound.endswith("0")
        match sound.rstrip("012"):
            case "NG":
                parts += [("n", ("",))] if after in ("K", "G") else [("n", ("",)), ("g", ("",))]
            case "ER":
                parts += [("", ("a", "e", "o") if weak else ("a",)), ("r", ("",))]
            case "AH" | "IH" if weak:
                follows_a_vowel = parts and not parts[-1][0]
                parts.append(("", (*_WEAK, "") if follows_a_vowel else _WEAK if after else ("A", "a")))
            case consonant if consonant in _ENGLISH_CONSONANTS:
                parts.append((_ENGLISH_CONSONANTS[consonant], ("",)))
            case vowel:
                parts.append(("", _ENGLISH_VOWELS[vowel]))
    yield _put_together(parts)
    if said[-1] == "Z":
        yield _put_together([*parts[:-1], ("s", ("",))])


@dataclass(frozen=True, slots=True)
class _English:
    known: dict[str, list[list[str]]]
    """The common words, the most common first, with the ways they're said."""
    everyday: frozenset[str]
    """Those that are ordinary words, and no names."""
    by_consonants: dict[str, list[tuple[float, str, Sounds]]]
    """With what a word costs for being less common."""


@cache
def _english() -> _English:
    known: dict[str, list[list[str]]] = {}
    by_consonants = defaultdict[str, list[tuple[float, str, Sounds]]](list)
    for line in _lines("software.txt") + _lines("english.txt"):
        word, *said = line.split()
        known.setdefault(word.lower(), []).append(said)
        for sounds in _sounds_of_english(said):
            by_consonants[sounds.consonants].append((len(known) / 200_000, word, sounds))
    everyday = frozenset(word for word in (line.split()[0] for line in _lines("english.txt")) if word.islower())
    return _English(known, everyday, dict(by_consonants))


def _as_english(word: str, sounds: Sounds) -> tuple[float, str]:
    """The English word that sounds most like it and how far apart they are, or 1 and nothing."""
    if _HINDI_ONLY.search(word):
        return 1, ""
    found = [
        (sounds.apart(its) + rare, english)
        for rare, english, its in _english().by_consonants.get(sounds.consonants, ())
    ]
    apart, english = min(found, default=(1.0, ""))
    vowels = sum(1 for ways in sounds.vowels if ways[0])
    if apart <= (0.25 if vowels < 2 else 0.35 if vowels == 2 else 0.42):
        return apart, english
    # "सेटअप" and "फ्रंटएंड" are two words in one, and the second begins with a vowel.
    if two := re.fullmatch(rf"([{HINDI}]{{2,}}?)([अआइईउऊएऐओऔऑ][{HINDI}]+)", word):
        parts = [_by_hand().get(_plain(part)) or _as_english(part, _sounds_of_hindi(part))[1] for part in two.groups()]
        if all(part in _english().known for part in parts):
            return 0.3, "".join(parts)
    return 1, ""


_LETTER_NAMES = {
    "ए": "A", "बी": "B", "सी": "C", "डी": "D", "ई": "E", "एफ": "F", "जी": "G", "एच": "H", "आई": "I", "आइ": "I",
    "जे": "J", "के": "K", "एल": "L", "एम": "M", "एन": "N", "ओ": "O", "पी": "P", "क्यू": "Q", "आर": "R", "एस": "S",
    "टी": "T", "यू": "U", "वी": "V", "डब्ल्यू": "W", "डब्लू": "W", "एक्स": "X", "वाई": "Y", "जेड": "Z",
}  # fmt: skip
_A_LETTER = "|".join(sorted(_LETTER_NAMES, key=len, reverse=True))


def _read_out(word: str) -> str | None:
    """Two or more letters of the alphabet that are said one by one."""
    if not re.fullmatch(f"(?:{_A_LETTER}){{2,}}", word := _plain(word)):
        return None
    read = ""
    while word:
        # The next letter is one that leaves only whole letters: "जेडब्ल्यूटी" is J W T, and not Z and a rest.
        name = next(one for one in _LETTER_NAMES if re.fullmatch(f"{one}(?:{_A_LETTER})*", word))
        read += _LETTER_NAMES[name]
        word = word.removeprefix(name)
    return read


def _sounds_of_name(word: str) -> Iterator[Sounds]:
    """How a special word may be said: as English if it's known, and as it's spelled."""
    for said in _english().known.get(word.lower(), ()):
        yield from _sounds_of_english(said)
    yield _sounds_of_spelling(word)


_SPELLED = (
    ("tch", "C"), ("chh", "C"), ("ch", "C"), ("sh", "S"), ("ph", "f"), ("th", "t"), ("kh", "k"), ("gh", "g"),
    ("dh", "d"), ("bh", "b"), ("jh", "j"), ("ck", "k"), ("qu", "kv"), ("x", "ks"), ("q", "k"), ("z", "j"), ("w", "v"),
)  # fmt: skip
_SPELLED_VOWELS = {
    "a": ("a", "A"), "aa": ("A",), "ai": ("E", "e", "Ai"), "au": ("O", "Au"), "e": ("e", "i"), "ee": ("i",),
    "ea": ("i", "e"), "ei": ("e", "i"), "i": ("i", "Ai"), "ie": ("i", "Ai"), "o": ("o", "Q"), "oo": ("u",),
    "ou": ("Au", "u"), "oa": ("o",), "u": ("u", "a"),
}  # fmt: skip


def _sounds_of_spelling(word: str) -> Sounds:
    small = word.lower()
    small = re.sub(r"(?<=[^aeiou])e$", "", small)  # an `e` at the end isn't said
    small = re.sub(r"c(?=[eiy])", "s", small)
    small = re.sub(r"(?<=[^aeiou])y(?![aeiou])", "i", small)
    for spelled, sound in _SPELLED:
        small = small.replace(spelled, sound)
    small = re.sub(r"c", "k", small)
    parts: list[tuple[str, tuple[str, ...]]] = []
    for found in re.finditer(r"[aeiou]+|[^aeiou]", small):
        run = found[0]
        if run[0] in "aeiou":
            parts.append(("", _SPELLED_VOWELS.get(run, (run.replace("a", "A"),))))
            if run == "e" and re.match(r"[rl](?![aeiou])", small[found.end() :]):
                parts[-1] = ("", ("e", "a"))  # "Vercel"
        else:
            parts.append((run, ("",)))
    return _put_together(parts)


# Hindi words, by hand and by rule


@cache
def _by_hand() -> dict[str, str]:
    """What a word in Hindi script is in English letters. A line with the word alone stands for what the rule gives."""
    words = (line.split(maxsplit=1) for line in _lines("by_hand.txt"))
    return {_plain(word): spelled[0] if spelled else _by_rule(word) for word, *spelled in words}


@cache
def _spellings() -> frozenset[str]:
    return frozenset(spelled.lower() for spelled in _by_hand().values())


def _lines(name: str) -> list[str]:
    text = (SPELLING / name).read_text(encoding="utf-8")
    return [line for line in text.splitlines() if line and not line.startswith("#")]


def _by_rule(word: str) -> str:
    """Spell a Hindi word the way people type it."""
    letters = _without_silent(_letters(word))
    one_syllable = sum(1 for letter in letters if letter.vowel) == 1
    spelled = ""
    for place, letter in enumerate(letters):
        before, after = (letters[at] if 0 <= at < len(letters) else _Letter() for at in (place - 1, place + 1))
        if letter.consonant == "N":
            spelled += "m" if after.consonant in ("p", "f", "b", "bh", "m") else "n"
        elif letter.consonant == "w":
            spelled += "w" if after.vowel == "A" and (not before.vowel or before.unwritten) else "v"
        elif letter.consonant:
            spelled += letter.consonant
        else:
            spelled += _spell_vowel(
                letter.vowel,
                before,
                after,
                first=place == 0,
                last_sound=place >= len(letters) - 2,
                long=one_syllable and place < len(letters) - 1,
            )
    return spelled.replace("jn", "gy") if "ज्ञ" in word else spelled.replace("chch", "cch")


def _spell_vowel(vowel: str, before: _Letter, after: _Letter, *, first: bool, last_sound: bool, long: bool) -> str:
    if before.vowel in ("a", "A", "i", "I") and vowel in ("e", "I"):
        return "ye" if vowel == "e" else "yi"  # "गए" is "gaye", and "लिए" is "liye"
    if vowel == "e" and after.consonant == "N" and last_sound:
        return "ei"  # "में" is "mein"
    match vowel:
        case "A":
            return "aa" if long or first else "a"
        case "I":
            return "ee" if long else "i"
        case "U":
            return "oo" if long or after.consonant == "N" else "u"
        case "E" | "O" | "Q":
            return {"E": "ai", "O": "au", "Q": "o"}[vowel]
    return vowel


def _without_silent(letters: list[_Letter]) -> list[_Letter]:
    """Without each unwritten `a` that isn't said: the last, and one with a vowel and a consonant on both sides."""
    letters = list(letters)
    # The last one is said after two consonants if it's hard to end on them: "राज्य" is "rajya".
    if len(letters) > 2 and letters[-1].unwritten:
        before, last = letters[-3].consonant, letters[-2].consonant
        if not (before and last in ("y", "r", "w")):
            letters.pop()
    place = len(letters) - 3
    while place >= 2:
        around = letters[place - 2], letters[place - 1], letters[place + 1], letters[place + 2]
        vowel, consonant, next_consonant, next_vowel = around
        if (
            letters[place].unwritten
            and (vowel.vowel and consonant.consonant)
            and (next_consonant.consonant not in ("", "N") and next_vowel.vowel)
        ):
            del letters[place]
        place -= 1
    return letters
