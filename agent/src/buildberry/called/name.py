"""Finds out from the words of one line whether somebody speaks to the agent, and which of them are for it.

It listens to its name at the start or the end of a sentence. Fillers may stand around it, and in mid-sentence a comma
and an "and" or "so" before it can begin a new one. Its name also comes up when people talk about it, so what
stands around it counts too: "<name> ne sahi bola" isn't said to it, and "<name>, yeh final hai" is. When the words
don't tell, it isn't meant.

This is the only place that decides it. What's said to the agent is carried out by `called`, and the notes read the rest
of the line.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache
from typing import Literal

from ..brand import brand
from ..hearing.letters import HINDI, EnglishLetters

type Kind = Literal["question", "order", "unfinished", "bare", "hello", "bye", "stop", "end"]
"""`unfinished`: something was said to it, and it's neither a question nor an order yet. `bare`: only its name. `end`:
it's told to end the meeting.

After a `hello` often comes more, like after its name alone.
"""


@dataclass(frozen=True)
class Said:
    """What somebody says to the agent in one line."""

    kind: Kind
    words: str
    """What's said to it, without its name."""
    rest: str
    """The rest of the line, which isn't for it."""


_FILLERS = "u+h+|u+m+|e+rm*|h+m+"
_EXAMPLES = "like|for example|matlab"
"""Fillers too. Right before its name they may also mean it: "a helper like <name>"."""
_HELLOS = "hi|hii|hello|helo|namaste|namaskar|good (?:morning|afternoon|evening)"
_OPENERS = (
    f"hey|he|{_HELLOS}|oye|{_FILLERS}|{_EXAMPLES}|now|"
    "ok|okay|arre|are|acha|accha|achha|haan|han|yes|yaar|so|toh|to|aur|and|but|also|suno|sun|"
    "theek hai|thik hai|please|waise|chalo|chal|nahi|bas|ek minute|ek second|ek baat|one second|quick question|"
    "ek (?:sawaal|question)(?: hai)?"
)
"""Said before its name, when its name still begins the sentence."""

_YES = re.compile(r"\b(?:haan|han|yes|theek hai|thik hai|ok|okay|chalo)\b", re.I)
"""The openers that may agree to what was said before."""
_HELLO = re.compile(rf"^\W*(?:{_HELLOS})(?:\W+(?:{_HELLOS}|there))*\W*$", re.I)
"""Nothing else was said. "Hey" isn't one: it calls the agent."""
_BYE = re.compile(
    r"^\W*(?:(?:ok|okay|chalo|theek hai|thanks?(?: you)?|acha|achha)\W+)*"
    r"(?:good ?bye|bye|by[ -]by|alvida|tata)(?:[ ,-]+(?:bye?|everyone|all|guys))*\W*$",
    re.I,
)
_ONLY_OPENERS = re.compile(rf"^(?:(?:{_OPENERS})\b[\s,]*)*$", re.I)
_BEGINS_AGAIN = re.compile(rf"^(.*?,)\s*((?:(?:{_OPENERS})\b[\s,]*)+)$", re.I)
"""Openers after a comma, as in "the work has started, and <name>, how are you?": a new sentence, if it goes on so."""
_AN_EXAMPLE = re.compile(rf"\b(?:{_EXAMPLES})\s*$", re.I)
_GOES_ON_ABOUT_IT = re.compile(r"^\s*,\s*(?:(?:which|who|jo)\b(?!.*\?)|(?:and|or|aur|ya)\b)", re.I)
"""After its name in mid-sentence: "the board, and <name>, which answers questions"."""
_FOR_IT_AT_ONCE = re.compile(
    r"^\s*(?:(?:finali[sz]e|(?:can|could|will|would) you|please|note (?:this|that|it|down|kar))\b"
    r"|(?:what|why|when|where|who|how)(?:'s|’s| (?:is|are|was|were|do|does|did|can|should|will|would|many|much)\b))",
    re.I,
)
"""Without a comma after its name, only this is surely said to it: "and <name> told us what to do" isn't."""
_BEFORE_AN_ORDER = re.compile(r"^(?:(?:and|so|aur|toh|please|(?:can|could|will|would) you)\b[\s,]*)+", re.I)
_FILLER_FIRST = re.compile(rf"^\W*(?:(?:{_FILLERS})\b\W*)+", re.I)
_CALLS_OUT = re.compile(r"\b(?:hey|he|hi|hello|oye|suno)[\s,]*$", re.I)

_QUESTION = re.compile(
    r"\?|\b(?:kya|kyun|kyu|kyon|kyoon|kab|kahan|kidhar|kaun|kon|kisne|kisko|kisk[aie]|kitn[aei]|kais[aei]|kauns[aei]|"
    r"what|why|when|where|who|whose|which|how|did we|do we|have we|batao|bata|batana|bataiye|bolo|tell|samjhao|"
    r"samjha do|explain|remind|yaad dila(?:o|na|do)?|summari[sz]e|summary|recap|sunao)\b",
    re.I,
)
_DO = r"(?:kar|karo|karna|kardo|kar do|kar lo|kar lena|kar dena|karlo|kijiye|lo|lena|do|dena)"
_NOTE = rf"(?:note|record)(?: (?:{_DO}|this|that|it|down))+|note that|likh {_DO}|likho|yaad rakh(?:o|na|lo)|remember"
_DOC = r"(?:planning|plan) (?:docs?|document|file)"
_PUT = rf"(?:daal|dal|likh|rakh|jod|(?:add|save|note|put) kar) ?{_DO}|daalo|dalo|rakho|jodo"
_PLAN = rf"{_DOC} (?:mein|me|main|mai|pe|par)\b.{{0,40}}\b(?:{_PUT})|(?:put|add|save|write|drop)\b.{{1,60}}\b{_DOC}"
"""It's told to put something into the planning doc."""
_ORDER = re.compile(
    rf"\b(?:{_NOTE}|undo|revert|wapas|hata {_DO}|hatao|(?:add|change|replace|update|assign|mark|set) (?:{_DO}|\w+ as)"
    r"|final (?:hai|karo|kar|kardo|rakho|maano)|(?:is|that's|thats|it's|mark it) final|make (?:\w+ ){1,6}final"
    r"|finali[sz]e"
    rf"|(?:sirf|only|just|bas) (?:ek |an? )?idea|idea (?:hi )?(?:hai|rakho)|owner|{_PLAN})\b",
    re.I,
)
_ONLY_NOTE = re.compile(rf"^\W*(?:please |zara |ek cheez )*(?:{_NOTE})(?: ki| please| na)*\W*$", re.I)
"""It's told to note something, and not what. "Yeh note kar lo" isn't that: it means what was said before."""

_STOP_WORDS = (
    r"stop(?: it| karo| now| talking| please)?|ruko|ruk ja(?:o|iye)?|ruk|bas(?: karo?)?|chup(?: raho| karo| ho jao)?|"
    r"enough|quiet|shut up|ek (?:minute|min|second|sec)|wait|hold on|rehne do|chh?odo|cancel"
)
_STOP = re.compile(rf"^\W*(?:(?:arre|are|please|haan|ok|okay)\W+)?(?:{_STOP_WORDS})(?=\W*$|\s*[,.!;])", re.I)
_RUKO_ALONE = re.compile(
    r"^\W*(?:(?:arre|are|haan|nahi|bas|ok|okay)\W+)*(?:ruko|ruk jao?|ruk)(?:\W+(?:ruko|ruk jao?|ruk))*\W*$", re.I
)
"""This alone is meant for whoever speaks. "Ruko, humne toh ..." is talk."""

_THANKS = re.compile(
    r"^\W*(?:(?:thanks?(?: you)?|thank you|shukriya|dhanyavaad|good(?: one| job)?|great|nice|perfect|awesome|"
    r"sahi(?: hai)?|theek hai|okay|ok|got it|wah|sorry)\W*)+$",
    re.I,
)
_END = r"(?:end|stop|finish|close|wrap up|conclude|khatam|khatm|band|over)"
_MEETING = r"(?:(?:the|this|our|yeh|ye|is|apni|hamari|aaj ki) )?(?:meeting|call)(?: ko)?"
_KAR_DO = (
    r"(?:kar ?do|karo|kar ?dijiye|kijiye|kar ?dena|karna|kar ?dete hain|karte hain"
    r"|kar (?:sakte|sakti) (?:ho|hai)(?: kya)?)"
)
_NOW = r"(?:now|here|for (?:today|now)|then|please|pls|ab|abhi|yahin|yahi|na|bas|toh|to|zara|thanks|thank you|bye)"
_ENDS_THE_MEETING = re.compile(
    rf"^\W*(?:(?:{_OPENERS}|{_NOW}|just|now|all ?right|(?:can|could|will|would) you|you can|let's|lets|let us)\W+)*"
    rf"(?:(?:end|stop|finish|close|wrap up|conclude) {_MEETING}"
    rf"|{_MEETING}(?: {_NOW})* {_END} {_KAR_DO}"
    rf"|{_END} {_KAR_DO} {_MEETING})"
    rf"(?:\W+{_NOW})*\W*$",
    re.I,
)
"""The whole sentence, so that "meeting khatam karne se pehle" and "end the meeting page" aren't it."""

_ABOUT_IT_NEXT = re.compile(
    r"^(?:'s|’s|ne|ko|k[aeio]|se|pe|par|me|mein|tak|wal[aei]|bhi|hi|jais[aei]|aur|and|or|ya|is|was|has|had|does|should|"
    r"naam|name|app|demo|model|tool|feature|live|"
    r"will(?! you)|would(?! you)|can(?! you)|could(?! you)|isn't|doesn't|"
    r"\w+ (?:rah[aei]|thi|tha)|(?:\w+ )?\w+e(?:ga|gi|nge))\b",
    re.I,
)
_IT_IS_DOING = re.compile(r"^(?!.*\b(?:kaun|kon|kis\w*|who)\b).*\brah[ai] (?:hai|tha|thi)\b", re.I)
"""Without a comma, "<name> theek se sun rahi hai?" is about what it does."""
_ABOUT_IT_BEFORE = re.compile(
    r"\b(?:the|an?|ask|called|named|naam|with|to|for|by|from|of|about|in|on|as|like|aur|and|or|ya|jaise|matlab|bossa|aws)$",
    re.I,
)
_SENTENCES = re.compile(r"(?<=[.?!।])\s+")


class Name:
    """The name the agent listens to, and how it's misheard."""

    def __init__(self, name: str, misheard: Iterable[str] = (), others: Iterable[str] = ()) -> None:
        """`others` are names it doesn't listen to, even if its own is a part of them."""
        self._in_english_letters = EnglishLetters([name])
        forms = sorted({name, *misheard}, key=len, reverse=True)
        self._name = re.compile(rf"(?<!\w)(?:{'|'.join(map(re.escape, forms))})(?!\w)", re.I)
        self._others = [re.compile(rf"(?<!\w){re.escape(one)}(?!\w)", re.I) for one in others]

    def said(self, text: str) -> Said | None:
        """What this line says to the agent, or None if it isn't spoken to."""
        if re.search(f"[{HINDI}]", text):  # English letters stay as they are: "nava" means new
            text = self._in_english_letters(text)
        text = text.strip()
        sentences = _SENTENCES.split(text)
        for place, sentence in enumerate(sentences):
            hidden = sentence
            for other in self._others:
                hidden = other.sub(lambda found: "_" * len(found[0]), hidden)
            for found in self._name.finditer(hidden):
                before, after = sentence[: found.start()], sentence[found.end() :]
                if said := _meant(sentences[:place], before, after, sentences[place + 1 :]):
                    return said
        return None

    def stops(self, text: str) -> Literal["now", "if_nothing_follows"] | None:
        """Whether this ends an answer that's being spoken. The line may still go on."""
        said = self.said(text)
        if said and said.kind not in ("bare", "hello"):
            return "now"
        return "if_nothing_follows" if said or only_ruko(text) else None


def only_ruko(text: str) -> bool:
    return _RUKO_ALONE.match(text) is not None


def tells_to_stop(text: str) -> bool:
    """Whether these words, said to the agent, are only for silencing it."""
    stop = _STOP.match(text)
    return stop is not None and not shape(text[stop.end() :])


def ends_the_meeting(sentence: str) -> bool:
    """Whether this sentence, said to the agent, tells it to end the meeting."""
    return _ENDS_THE_MEETING.match(sentence) is not None


def _meant(earlier: list[str], before: str, after: str, later: list[str]) -> Said | None:
    """What's said to the agent, with its name between `before` and `after` in one of these sentences."""
    comma_before = before.rstrip().endswith(",")
    comma_after = re.match(r"\s*[,:;!?.…–—-]", after) is not None
    said_after = after.strip(" ,:;!?.…–—-")
    if not said_after:
        said_before = before.strip(" ,")
        if _BYE.match(said_before):
            return Said("bye", said_before, _join(*earlier, *later))
        if _ONLY_OPENERS.match(before):
            if _AN_EXAMPLE.search(before):
                return None
            return _after_the_name(earlier, before, [after, *later])
        if ends_the_meeting(said_before):
            return Said("end", said_before, _join(*earlier, *later))
        stop = _STOP.match(said_before)
        if not (stop or shape(before + ("?" if "?" in after else ""))):
            return None
        if not comma_before and _ABOUT_IT_BEFORE.search(said_before):
            return None
        kind: Kind = "stop" if stop else shape(said_before + after) or "question"
        return Said(kind, said_before + (after.strip() or ""), _join(*earlier, *later))

    begins = _ONLY_OPENERS.match(before) is not None
    if not begins and not (comma_before and comma_after):
        if again := _begins_again(before, after):
            earlier, before = [*earlier, again[0]], again[1]
        elif not _filler_and_order(after):
            return None
    if not comma_after and (_ABOUT_IT_NEXT.match(after.lstrip()) or _IT_IS_DOING.match(after)):
        return None
    said = _after_the_name(earlier, before, [after, *later])
    if said is None or (said.kind == "unfinished" and not (begins and (comma_after or _CALLS_OUT.search(before)))):
        return None
    return said


def _begins_again(before: str, after: str) -> tuple[str, str] | None:
    """What stands before the sentence that begins with its name in the middle of this one, and that one's openers."""
    again = _BEGINS_AGAIN.match(before)
    if again is None or _AN_EXAMPLE.search(before) or _GOES_ON_ABOUT_IT.match(after):
        return None
    if not (after.lstrip().startswith(",") or _FOR_IT_AT_ONCE.match(after)):
        return None
    return again[1].strip(" ,"), again[2]


def _filler_and_order(after: str) -> bool:
    """Whether a filler and an order follow its name: "we'll go with <name>, uh, and finalize Postgres"."""
    filler = _FILLER_FIRST.match(after)
    if filler is None:
        return False
    order = _BEFORE_AN_ORDER.sub("", after[filler.end() :])
    return _ORDER.match(order) is not None


def _after_the_name(earlier: list[str], before: str, sentences: list[str]) -> Said | None:
    rest = [*earlier, before.strip(" ,") if _YES.search(before) or not _ONLY_OPENERS.match(before) else ""]
    sentences = [sentence for sentence in sentences if sentence.strip(" ,:;!?.…–—-")]
    if not sentences:
        # "Postgres kyun? <name>?"
        if earlier and shape(earlier[-1]):
            return Said(shape(earlier[-1]) or "question", earlier[-1], _join(*earlier[:-1]))
        if _HELLO.match(before):
            return Said("hello", before.strip(" ,"), _join(*earlier))
        return Said("bare", "", _join(*rest))
    sentences[0] = sentences[0].lstrip(" ,:;!?.…–—-")
    sentences[0] = _FILLER_FIRST.sub("", sentences[0]) or sentences[0]
    kind, words, others = split(sentences)
    if kind == "end":
        return Said(kind, words, _join(*rest, *others))
    if len(sentences) == 1 and _HELLO.match(sentences[0]):
        return Said("hello", sentences[0].strip(" ,.!"), _join(*rest))
    if _BYE.match(sentences[0]) or re.match(r"^by\W*$", sentences[0], re.I):  # "by" is what's often heard for "bye"
        return Said("bye", sentences[0].strip(" ,.!"), _join(*rest, *sentences[1:]))
    if stop := _STOP.match(sentences[0]):
        following = sentences[0][stop.end() :].lstrip(" ,.!;")
        if not shape(following):
            return Said("stop", sentences[0], _join(*rest, *sentences[1:]))
        sentences[0] = following
    if _THANKS.match(sentences[0]) and not any(map(shape, sentences[1:2])):
        return None
    kind, words, others = split(sentences)
    return Said(kind, words, _join(*rest, *others))


def split(sentences: list[str]) -> tuple[Kind, str, list[str]]:
    """What in these sentences is for the agent, when its name came just before: up to the first question or order."""
    for place, sentence in enumerate(sentences):
        if ends_the_meeting(sentence):
            return "end", sentence, [*sentences[:place], *sentences[place + 1 :]]
        if kind := shape(sentence):
            end = place + 1
            if _ONLY_NOTE.match(sentence):
                if end == len(sentences):
                    return "unfinished", _join(*sentences), []
                end += 1
            return kind, _join(*sentences[:end]), sentences[end:]
    return "unfinished", _join(*sentences), []


def in_sentences(text: str) -> list[str]:
    return _SENTENCES.split(text.strip())


def shape(text: str) -> Literal["question", "order"] | None:
    """What these words look like. Claude has the last word on it."""
    order = _ORDER.search(text)
    asks = re.sub(r"\b(?:can|could|will|would) you\b", "", text, flags=re.I)
    asks = asks.rstrip(" ?") if order and asks != text else asks
    if _QUESTION.search(asks) and not (order and re.match(rf"(?:{_NOTE})\b", asks.strip(), re.I)):
        return "question"
    return "order" if order else None


def _join(*parts: str) -> str:
    return " ".join(part.strip() for part in parts if part.strip(" ,"))


@cache
def agents_name(misheard: tuple[str, ...]) -> Name:
    names = brand()
    others = (names.product, names.site, names.pr_check, names.extension)
    return Name(names.agent.name, misheard, [other.name for other in others])
