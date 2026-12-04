"""Looks a public fact up on the web, such as a version or a price.

All that goes out is one question, which a stranger could have asked. It's checked here before it's sent, so nothing of
the team's talk, records or names is in it. What comes back is only ever spoken: it can't change the board. It has to
stand on a site that the search really found, and the program says which one. Claude sometimes names another, such as
the official site when the fact was on somebody else's page: then it's asked once more. Otherwise the agent says that
it couldn't check, and doesn't guess.
"""

import asyncio
import logging
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass

from ..brand import brand
from ..claude import Checker, Claude, ClaudeError, prompt
from ..contracts.base import Ms
from ..contracts.decision import DecisionRecord
from ..contracts.events import Line
from ..hub.state import State
from ..notes.words import as_json, people_in, says, settled_lines
from ..settings import SettingsError
from .reply import Language, first_sentences, spoken

log = logging.getLogger(__name__)

JOB = "look_up"
VERSION = 2
MOST_SENTENCES = 2
AGAIN_SECONDS = 6.0
"""For asking once more. People are waiting, and have waited for the first answer already."""

ONE_SECOND: dict[Language, str] = {"Hindi-English": "Ek second, dekhta hoon.", "English": "One second, let me check."}
"""Said at once, because a search takes some seconds."""
FROM: dict[Language, str] = {"Hindi-English": "Yeh {site} pe likha hai.", "English": "That's from {site}."}
NOT_FOUND: dict[Language, str] = {
    "Hindi-English": "Abhi web pe check nahi ho paya, aur andaza main nahi lagaunga.",
    "English": "I couldn't check that on the web just now, and I won't guess.",
}
NOT_PUBLIC: dict[Language, str] = {
    "Hindi-English": "Yeh web pe nahi dhoondhunga, isme team ki baat bahar chali jaayegi.",
    "English": "I won't search the web for that, because it would give away something of the team's.",
}

LONGEST_QUESTION = 200
COPIED_WORDS = 5
"""This many words in a row that stand in the records, on the board or in the talk are taken from there."""
_COMMON = """
    a an the is are was were be do does did has have of in on at to for from with and or by it its this that what which
    when where who how much many latest newest current stable new version release released date price cost down now
    today there any
"""
"""Words of nearly every such question. A row of them says nothing about a team."""
_SOURCE = re.compile(r"\bsource:[ *`]*(?:https?://)?(?:www\.)?([\w.-]+\.[a-z]{2,})(?:/\S*)?", re.I)
_PAGE = r"(?:(?:web)?site|page|blog|docs|changelog|releases?)"
_WHERE = rf"(?:according to|as per|per(?= [^,]{{0,40}}\b{_PAGE}\b))"
_CREDITS = re.compile(
    rf"^{_WHERE} [^,]+, *"
    rf"|^[^,]{{0,60}}?\b{_PAGE} ke (?:hisaab se|mutabik|anusaar),? *"
    rf"|^[^,]{{0,60}}?\b{_PAGE} says (?:that )?"
    rf"|,? {_WHERE} (?:(?!\. ).)+?(?=[.!]?$|\. )",
    re.I,
)
"""Where Claude says that it's from. The program says that itself, as it knows what was found."""
_NAMES_A_SITE = re.compile(rf"\bofficial\b.{{0,40}}\b{_PAGE}\b", re.I)
_SITE = re.compile(r"\b[\w-]+(?:\.[\w-]+)*\.(?:com|org|net|dev|io|app|in|ai|co|cloud)\b", re.I)
_ADDRESS = re.compile(r"\(?\b(?:https?://|www\.)\S+", re.I)


@dataclass(frozen=True)
class _Found:
    text: str
    at: Ms


class LookedUp:
    """What was found in this meeting, for when the same is asked again."""

    def __init__(self, minutes: float) -> None:
        self._minutes = minutes
        self._found: dict[tuple[str, Language], _Found] = {}

    def get(self, question: str, language: Language, now: Ms) -> str | None:
        found = self._found.get((_same(question), language))
        if found is None or now - found.at > self._minutes * 60_000:
            return None
        log.info("%r was looked up %.0f s ago", question, (now - found.at) / 1000)
        return found.text

    def keep(self, question: str, language: Language, now: Ms, text: str) -> None:
        self._found[_same(question), language] = _Found(text, now)


async def look_up(
    claude: Claude,
    state: State,
    records: Mapping[str, DecisionRecord],
    question: str,
    language: Language,
    lines: Sequence[Line],
    before: LookedUp,
    say: Callable[[str], None],
) -> str:
    """Find it and say it. `lines` are the ones it was asked in. Gives back all that was said."""
    if why := gives_away(question, state, records, lines):
        log.warning("a question wasn't looked up: %s", why)
        say(NOT_PUBLIC[language])
        return NOT_PUBLIC[language]
    if known := before.get(question, language, state.clock):
        say(known)
        return known
    say(ONE_SECOND[language])
    found = await _search(claude, state, question, language)
    if found:
        before.keep(question, language, state.clock, found)
    then = f" {found or NOT_FOUND[language]}"
    say(then)
    return ONE_SECOND[language] + then


async def _search(claude: Claude, state: State, question: str, language: Language) -> str | None:
    assert state.meeting is not None
    words, today = state.meeting.words, f"{state.meeting.began_at:%Y-%m-%d}"

    pages_found = False
    wrong: list[str] = []

    def credits_another(fact: str, checker: Checker) -> bool:
        named = (site[0] for site in _SITE.finditer(fact) if site[0].lower() not in question.lower())
        return _NAMES_A_SITE.search(fact) is not None or not all(map(checker.site, named))

    def check(text: str, checker: Checker) -> str | None:
        nonlocal pages_found
        pages_found = bool(checker.pages)
        if _says_not_found(text):
            pages_found = False  # there's nothing to ask again
            return None
        sources = list(_SOURCE.finditer(text))
        if not sources:
            raise ValueError(f"nothing says where it's from: {text[:80]}")
        ends = [source.start() for source in sources[1:]] + [len(text)]
        # Claude sometimes corrects itself with a second source, so the last one counts. What stands before it is
        # Claude weighing the pages.
        for source, end in reversed(list(zip(sources, ends, strict=True))):
            site = source[1].lower()
            if not checker.site(site):
                wrong.append(site)
            elif (fact := _fact(text[source.end() : end], words)) and not credits_another(fact, checker):
                return f"{fact} {FROM[language].format(site=site)}"
        return None

    async def ask() -> str | None:
        data: dict[str, object] = {
            "question": question,
            "today": today,
            "language": language,
        }
        if wrong:
            data["no_page_of"] = list(dict.fromkeys(wrong))
        try:
            return (await claude.ask_with_tools(JOB, prompt(JOB, VERSION), as_json(data), check=check)).value
        except (ClaudeError, SettingsError, ValueError) as error:
            log.warning("nothing was found: %s", error)
            return None

    if (found := await ask()) or not pages_found:
        return found
    log.info("pages were found, but the answer stands on none of them: it's asked once more")
    try:
        async with asyncio.timeout(AGAIN_SECONDS):
            return await ask()
    except TimeoutError:
        log.warning("asking once more took too long")
        return None


def _says_not_found(text: str) -> bool:
    lines = [line.strip(" .`*").lower() for line in text.splitlines()]
    return next((line for line in reversed(lines) if line), "") == "not found"


def _fact(text: str, words: Iterable[str]) -> str | None:
    """What's said of this, without addresses and without a word on where it's from."""
    said = first_sentences(spoken(_ADDRESS.sub("", text.lstrip(" .`*\n")), words), MOST_SENTENCES)
    if (fact := _CREDITS.sub("", said).strip()) != said:
        said = fact[:1].upper() + fact[1:]
    if not re.search(r"\w", said):
        return None
    return said if said[-1] in ".!?…" else f"{said}."


def gives_away(
    question: str, state: State, records: Mapping[str, DecisionRecord], but: Iterable[Line] = ()
) -> str | None:
    """What in this question isn't for strangers, or None. The words of the lines `but` were meant to be looked up."""
    if len(question) > LONGEST_QUESTION or re.search(r"@|://", question):
        return "it isn't a plain, short question"
    if any(says(name, question) for name in _names(state, records)):
        return "it has a name in it"
    meant = {line.id for line in but}
    texts = [line.text for line in settled_lines(state) if line.id not in meant]
    texts += [card.text for card in state.replay.board.cards]
    for record in records.values():
        shared, moment = record.shared, record.private.moment
        texts += [shared.title, shared.choice, shared.why, moment.words if moment else ""]
        texts += [text for one in shared.rejected for text in (one.option, one.why)]
        texts += [condition.text for condition in shared.conditions]
    asked = _rows(question)
    if any(asked & _rows(text) for text in texts):
        return "it has words of the team in it"
    return None


def _names(state: State, records: Mapping[str, DecisionRecord]) -> set[str]:
    """Everybody the team knows, by each of their names, and what the meeting is called."""
    names = brand()
    people = people_in(state)
    for record in records.values():
        private = record.private
        people |= {name for name in (private.owner, private.confirmed_by) if name}
        if private.moment and private.moment.speaker:
            people.add(private.moment.speaker)
    parts = {part for name in people for part in name.split() if len(part) > 2}
    title = {state.meeting.title} if state.meeting and " " in state.meeting.title.strip() else set()
    return people | parts | title | {names.agent.name, names.product.name}


def _rows(text: str) -> set[tuple[str, ...]]:
    """Every row of words in it that says something."""
    words = re.findall(r"\w+", text.lower())
    rows = (tuple(words[at : at + COPIED_WORDS]) for at in range(len(words) - COPIED_WORDS + 1))
    return {row for row in rows if len(set(row).difference(_COMMON.split())) > COPIED_WORDS // 2}


def _same(question: str) -> str:
    return " ".join(re.findall(r"\w+", question.lower()))
