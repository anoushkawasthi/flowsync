"""Says how the project is going and who has which job.

The first line of an answer says that one of these is needed, so nothing is slower when neither is. The program looks at
GitHub, at the jobs of all meetings and at the decisions by itself, and Claude then says what's there in two or three
sentences. A sentence with a name or a number that wasn't found is left out. What can't be reached is named, and never
guessed.
"""

import asyncio
import logging
import os
import re
import shutil
import subprocess
from collections.abc import AsyncGenerator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date
from typing import Any

from pydantic import BaseModel

from ..claude import Checker, Claude, ClaudeError, prompt
from ..contracts.decision import DecisionRecord
from ..hub.state import State
from ..lookups import jobs
from ..lookups.jobs import JobsAsked
from ..lookups.progress import Progress, ProgressAsked, project_repo
from ..notes.words import as_json, people_in, says, still_final
from ..settings import SettingsError
from .look_up import ONE_SECOND
from .reply import Language, ToLookUp, first_sentences, spoken

log = logging.getLogger(__name__)

JOB = "project"
VERSION = 1
MOST_SENTENCES = 3
MOST_DAYS = 30
SECONDS = 5.0
"""A lookup has its own limit. This one is for when it doesn't keep to it."""
LAST_DECISIONS = 5

WHOSE: dict[Language, str] = {
    "Hindi-English": "Kiske jobs dekhne hain?",
    "English": "Whose jobs should I look at?",
}
"""Asked when somebody wants to know their own jobs, and nobody has named their voice."""
NO_GITHUB: dict[Language, str] = {
    "Hindi-English": "GitHub abhi check nahi ho paya.",
    "English": "I couldn't check GitHub just now.",
}
NO_JOBS: dict[Language, str] = {
    "Hindi-English": "Jobs abhi check nahi ho paaye.",
    "English": "I couldn't check the jobs just now.",
}
NOTHING_CHECKED: dict[Language, str] = {
    "Hindi-English": "Yeh abhi check nahi ho paya, aur andaza main nahi lagaunga.",
    "English": "I couldn't check that just now, and I won't guess.",
}

_FOUND = "Progress of "
"""How the progress begins when GitHub has answered."""
_DAY = re.compile(r"\b\d{4}-\d\d-\d\d\b")
_WORD = re.compile(r"[^\W_]+")
_NUMBERS = {
    word: str(number)
    for number, words in enumerate(
        (
            "two",
            "three teen",
            "four chaar char",
            "five paanch panch",
            "six chhe",
            "seven saat",
            "eight aath",
            "nine nau",
            "ten das",
        ),
        start=2,
    )
    for word in words.split()
}
"""Without those that mean something else too, such as "do" and "ek"."""
_ALWAYS_KNOWN = {"github", "pr", "prs", "i", "ok", "aaj", "kal", "today", "tomorrow", "yesterday"}


@dataclass(frozen=True)
class Lookups:
    """Where it looks. Each gives short text with facts."""

    progress: Callable[[ProgressAsked], Awaitable[str]] | None = None
    """None if the project has no repo."""
    jobs: Callable[[JobsAsked], Awaitable[str]] = jobs.run


@asynccontextmanager
async def open_lookups() -> AsyncGenerator[Lookups]:
    """The real ones. They remember for a while what they found, so they stay open.

    With an address of the repo that can't be used, everything but GitHub still works.
    """
    try:
        repo = project_repo()
        progress = Progress(repo, await asyncio.to_thread(github_token)) if repo.strip() else None
    except SettingsError as error:
        log.error("GitHub can't be looked at: %s", error)
        yield Lookups(_no_progress)
        return
    if progress is None:
        yield Lookups()
        return
    async with progress:
        yield Lookups(progress.run)


async def _no_progress(_: ProgressAsked) -> str:
    raise SettingsError("The repo in project.toml can't be used.")


def github_token() -> str:
    """The key for GitHub that this computer has, or nothing. A public repo can be read without one."""
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
    if token or not (gh := shutil.which("gh")):
        return token
    try:
        found = subprocess.run([gh, "auth", "token"], capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return found.stdout.strip() if found.returncode == 0 else ""


class _Reply(BaseModel):
    people: list[str]
    say: str


async def look_at_the_project(
    claude: Claude,
    state: State,
    records: Mapping[str, DecisionRecord],
    need: ToLookUp,
    question: str,
    who: str | None,
    lookups: Lookups,
    say: Callable[[str], None],
) -> str:
    """Find it and say it. `who` is the name of who asks, if it's known. Gives back all that was said."""
    language = need.language
    mine = need.what.strip(" .").lower() == "me"
    if need.where == "jobs" and mine and who is None:
        say(WHOSE[language])
        return WHOSE[language]
    say(ONE_SECOND[language])
    if need.where == "jobs":
        missing, found = await _jobs(lookups, need.what.strip(" .") if not mine else who, language)
    else:
        missing, found = await _progress(lookups, need.what, language)
        if found:
            found["decisions"] = _decisions(state, records)
    text = await _write(claude, state, records, found, question, who, language) if found else None
    then = " " + " ".join((*missing, text) if text else (NOTHING_CHECKED[language],))
    say(then)
    return ONE_SECOND[language] + then


async def _jobs(lookups: Lookups, who: str | None, language: Language) -> tuple[list[str], dict[str, Any]]:
    everybody = who is None or who.lower() == "everybody"
    found = await _tried("jobs", lookups.jobs(JobsAsked(who=None if everybody else who)))
    return ([], {"jobs": found}) if found else ([NO_JOBS[language]], {})


async def _progress(lookups: Lookups, days: str, language: Language) -> tuple[list[str], dict[str, Any]]:
    """What couldn't be reached, and what was found."""
    number = re.search(r"\d+", days)
    asked = ProgressAsked(days=min(max(int(number[0]), 1), MOST_DAYS) if number else 7)

    async def github() -> str | None:
        found = await _tried("progress", lookups.progress(asked)) if lookups.progress else None
        if found and not found.startswith(_FOUND):
            log.warning("there's no progress from GitHub: %s", found)
            return None
        return found

    merged, still_open, every = await asyncio.gather(
        github(),
        _tried("jobs", lookups.jobs(JobsAsked(open_only=True))),
        _tried("jobs", lookups.jobs(JobsAsked(open_only=False))),
    )
    found = {"github": merged, "open_jobs": still_open, "all_jobs": every}
    missing = [NO_GITHUB[language]] if lookups.progress and not merged else []
    missing += [NO_JOBS[language]] if not (still_open and every) else []
    return missing, {name: text for name, text in found.items() if text}


async def _tried(name: str, looking: Awaitable[str]) -> str | None:
    try:
        async with asyncio.timeout(SECONDS):
            return await looking
    except Exception as error:
        log.warning("the lookup of the %s went wrong: %r", name, error)
        return None


def _decisions(state: State, records: Mapping[str, DecisionRecord]) -> list[dict[str, str]]:
    """The newest that count, the last one first."""
    final = still_final(state, [record.shared for record in records.values()])
    final.sort(key=lambda one: one.decided_at, reverse=True)
    return [{"title": one.title, "decided": f"{one.decided_at:%Y-%m-%d}"} for one in final[:LAST_DECISIONS]]


async def _write(
    claude: Claude,
    state: State,
    records: Mapping[str, DecisionRecord],
    found: Mapping[str, Any],
    question: str,
    who: str | None,
    language: Language,
) -> str | None:
    assert state.meeting is not None
    words = state.meeting.words
    people = people_in(state) | {record.private.owner for record in records.values() if record.private.owner}
    facts = _with_weekdays(as_json({"today": f"{state.meeting.began_at:%Y-%m-%d}", "who": who, "found": found}))
    data = f"{facts}\n{as_json({'question': question, 'language': language})}"

    def check(reply: _Reply, checker: Checker) -> str:
        sentences = re.split(r"(?<=[.!?…])\s+", spoken(reply.say, words))
        kept = [one for one in sentences if one and _stands_in(one, facts, people | {*reply.people}, checker)]
        if not kept:
            raise ValueError("nothing of it was found")
        return first_sentences(" ".join(kept), MOST_SENTENCES)

    try:
        return (await claude.ask(JOB, prompt(JOB, VERSION), data, reply=_Reply, check=check)).value
    except (ClaudeError, SettingsError, ValueError) as error:
        log.warning("what was found couldn't be said: %s", error)
        return None


def _with_weekdays(text: str) -> str:
    """Every day with its name, so that nobody has to work it out: "Friday 4 December 2026"."""

    def named(found: re.Match[str]) -> str:
        try:
            day = date.fromisoformat(found[0])
        except ValueError:
            return found[0]
        return f"{day:%A} {day.day} {day:%B %Y}"

    return _DAY.sub(named, text)


def _stands_in(sentence: str, facts: str, people: set[str], checker: Checker) -> bool:
    """Whether every name and number of it was found."""
    known = {_plain(word) for word in _WORD.findall(facts)} | _ALWAYS_KNOWN
    words = _WORD.findall(sentence)
    claims = [word for at, word in enumerate(words) if word[0].isdigit() or (at and word[0].isupper())]
    claims += [word for word in words if word.lower() in _NUMBERS]
    claims += [part for name in people for part in name.split()[:1] if says(part, sentence)]
    unknown = [word for word in claims if not {_plain(word), _NUMBERS.get(word.lower())} & known]
    return all([checker.quote(word, facts) for word in unknown])


def _plain(word: str) -> str:
    return word.lstrip("0").lower() or "0"
