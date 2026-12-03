"""Looks a public fact up on the web, such as a version or a price.

All that goes out is one question, which a stranger could have asked. It's checked here before it's sent, so nothing of
the team's talk, records or names is in it. What comes back is only ever spoken: it can't change the board. It has to
name a site that the search really found. Otherwise the agent says that it couldn't check, and doesn't guess.
"""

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
VERSION = 1
MOST_SENTENCES = 2

ONE_SECOND: dict[Language, str] = {"Hindi-English": "Ek second, dekhta hoon.", "English": "One second, let me check."}
"""Said at once, because a search takes some seconds."""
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
_SOURCE = re.compile(r"source: ?(?:https?://)?([\w.-]+\.[a-z]{2,})/?", re.I)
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
    words = state.meeting.words

    def check(text: str, checker: Checker) -> str | None:
        if text.strip(" .`\n").lower() == "not found":
            return None
        lines = text.strip().splitlines()
        sources = (_SOURCE.fullmatch(line.strip(" `")) for line in lines)
        at, source = next(((at, source) for at, source in enumerate(sources) if source), (0, None))
        if source is None:
            raise ValueError(f"no line says where it's from: {text[:80]}")
        rest = "\n".join(lines[at + 1 :])  # what stands before it is Claude weighing the pages
        if not checker.site(source[1]):
            return None
        return first_sentences(spoken(_ADDRESS.sub("", rest), words), MOST_SENTENCES) or None

    data = as_json({"question": question, "today": f"{state.meeting.began_at:%Y-%m-%d}", "language": language})
    try:
        return (await claude.ask_with_tools(JOB, prompt(JOB, VERSION), data, check=check)).value
    except (ClaudeError, SettingsError, ValueError) as error:
        log.warning("nothing was found: %s", error)
        return None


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
