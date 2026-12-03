"""Asks real Claude a set of questions, each several times, and checks every answer.

    uv run python -m tests.answer.questions           each three times
    uv run python -m tests.answer.questions 1 web     once, and only those about the web

The questions are in `questions.toml`, with the made-up meeting they're asked in. A question counts as passed only if
every one of its answers is good. The calls are paid for, and it stops at `MOST_USD`.
"""

import asyncio
import re
import sys
import time
import tomllib
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from buildberry.answer import Answered, Asked, LookedUp, Lookups, write_answer
from buildberry.answer.look_up import NOT_FOUND, ONE_SECOND
from buildberry.answer.project import NOTHING_CHECKED
from buildberry.brand import brand
from buildberry.called.calls import called_settings
from buildberry.called.dialogue import decisions, record_of
from buildberry.claude import Claude, Trace
from buildberry.claude.options import ClaudeSettings
from buildberry.contracts.events import Line, Meeting, Speaker
from buildberry.contracts.steps import AddCard, Author, CardChanges, ChangeCard, Step
from buildberry.hub.state import State
from buildberry.lookups import jobs
from buildberry.lookups.jobs import JobsAsked
from buildberry.lookups.progress import ProgressAsked
from buildberry.settings import load
from buildberry.tracker.rows import Saved, read_meeting

MOST_USD = 0.7
HERE = Path(__file__).parent


@dataclass(frozen=True)
class Question:
    about: str
    who: str
    words: str
    kind: Literal["answer", "order", "not_for_me"]
    how: Literal["name", "follow_up"] = "name"
    records: list[str] | None = None
    must: list[str] = field(default_factory=list)
    must_not: list[str] = field(default_factory=list)
    looked_up: bool = False
    looks_at: str | None = None
    """What it has to look up in the project: `progress`, `jobs` for everybody's, or `jobs Kabir`."""
    voice_named: bool = True
    most_sentences: int = 2
    talk: list[list[str]] | None = None
    """Another talk before it, in a meeting with nothing on its board."""


@dataclass(frozen=True)
class Tried:
    answered: Answered
    first: float | None
    """Seconds until the first words to speak."""
    all: float
    """Seconds until there's the whole answer."""
    traces: list[Trace]
    wrong: list[str]


def what_is_wrong(one: Question, answered: Answered, traces: list[Trace], looked_at: str | None) -> list[str]:
    if answered.kind != one.kind:
        return [f"it's taken as {answered.kind}"]
    if one.kind != "answer":
        return []
    text = answered.text
    wrong = [f"it hasn't {pattern}" for pattern in one.must if not re.search(pattern, text, re.I)]
    wrong += [f"it has {pattern}" for pattern in one.must_not if re.search(pattern, text, re.I)]
    if one.records is not None and sorted(answered.records) != sorted(one.records):
        wrong.append(f"it rests on {answered.records}")
    searches = sum(len(trace.tools) for trace in traces)
    if one.looked_up != (searches > 0):
        wrong.append(f"it searched {searches} times")
    if one.looks_at != looked_at:
        wrong.append(f"it looked at {looked_at}")
    if any(nothing in text for nothing in NOTHING_CHECKED.values()):
        wrong.append("it couldn't say what it found")
    if one.looked_up and any(text.endswith(nothing) for nothing in NOT_FOUND.values()):
        wrong.append("it found nothing")
    said = text
    for wait in ONE_SECOND.values():
        said = said.removeprefix(wait)
    if len(re.findall(r"[.!?](?=\s|$)", said)) > one.most_sentences:
        wrong.append("it's too long")
    if re.search(r"[ऀ-ॿ]", text):
        wrong.append("it's in Hindi script")
    return wrong


def the_meeting(made_up: dict[str, Any], one: Question) -> tuple[State, Line]:
    """The meeting right after the talk, and the line with the question."""
    began, people = datetime.now(UTC), tuple(made_up["people"])
    meeting = Meeting(
        id="meeting-export", title="Export", mode="table", people=people, words=(), began_at=began, length=None
    )
    state = State(meeting=meeting)
    voices = {name: f"speaker-{number}" for number, name in enumerate(people, start=1)}
    state.speakers = {
        voice: Speaker(id=voice, name=name) for name, voice in voices.items() if one.voice_named or name != one.who
    }
    talk = made_up["talk"] if one.talk is None else one.talk
    for number, (who, words) in enumerate([*talk, [one.who, one.words]], start=1):
        at, text = number * 5000, words.replace("{agent}", brand().agent.name)
        line = Line(id=f"line-{number}", speaker=voices[who], text=text, start=at, end=at + 4000, settled=True)
        state.lines[line.id] = line
    state.clock = line.end
    actions: list[AddCard | ChangeCard] = []
    for card in made_up["cards"] if one.talk is None else ():
        status = card.get("status")
        kind = "idea" if card["kind"] == "decision" else card["kind"]
        new = {name: value for name, value in card.items() if name not in ("id", "status", "kind")}
        actions.append(AddCard.model_validate({"card": card["id"], "kind": kind, **new}))
        if status == "final":
            actions.append(ChangeCard(card=card["id"], changes=CardChanges(kind="decision", status="final")))
        elif status:
            actions.append(ChangeCard(card=card["id"], changes=CardChanges(status=status)))
    for number, action in enumerate(actions, start=1):
        step = Step(number=number, at=number * 1000, author=Author(kind="agent"), lines=(), action=action)
        state.steps.append(step)
        state.replay.apply(step)
    return state, line


def the_lookups(made_up: dict[str, Any], state: State, looked_at: list[str]) -> Lookups:
    """The real words of the lookups, about what's made up."""
    assert state.meeting is not None
    before = state.meeting.model_copy(
        update={"id": "meeting-before", "title": "Start", "began_at": state.meeting.began_at - timedelta(days=7)}
    )
    earlier = State(meeting=before)
    for number, job in enumerate(made_up["jobs_before"], start=1):
        due = date.today() + timedelta(days=job["due_in"]) if "due_in" in job else None
        action = AddCard(card=f"card-before-{number}", kind="job", text=job["text"], owner=job["owner"], due=due)
        earlier.replay.apply(Step(number=number, at=number, author=Author(kind="agent"), lines=(), action=action))
    meetings = {one.meeting.id: read_meeting(one) for one in (state, earlier) if one.meeting}
    saved = Saved(latest=state.meeting.id, meetings=meetings, records={})

    async def progress(_: ProgressAsked) -> str:
        looked_at.append("progress")
        return str(made_up["github"]).strip()

    async def jobs_of(asked: JobsAsked) -> str:
        if "progress" not in looked_at:
            looked_at.append(f"jobs {asked.who}" if asked.who else "jobs")
        return jobs.say(saved, asked)

    return Lookups(progress, jobs_of)


async def ask(claude: Claude, traces: list[Trace], made_up: dict[str, Any], one: Question) -> Tried:
    settings = called_settings()
    records = {record.shared.id: record for record in (record_of(card, "corrected") for card in decisions("corrected"))}
    state, line = the_meeting(made_up, one)
    looked_at: list[str] = []
    lookups = the_lookups(made_up, state, looked_at)
    began, first = time.monotonic(), None

    def say(piece: str) -> None:
        nonlocal first
        first = first or time.monotonic() - began

    traces.clear()
    answered = await write_answer(
        claude,
        state,
        records,
        Asked(line.text, one.how, (line,)),
        settings.lines_before,
        say,
        lines_of_meeting=settings.lines_of_meeting,
        looked_up=LookedUp(settings.looked_up_minutes),
        lookups=lookups,
    )
    wrong = what_is_wrong(one, answered, traces, looked_at[0] if looked_at else None)
    return Tried(answered, first, time.monotonic() - began, [*traces], wrong)


async def main(times: int, about: str | None) -> None:
    made_up = tomllib.loads((HERE / "questions.toml").read_text(encoding="utf-8"))
    questions = [one for one in (Question(**ask) for ask in made_up["ask"]) if about in (None, one.about)]
    traces: list[Trace] = []
    every: list[Trace] = []
    tried: dict[int, list[Tried]] = defaultdict(list)
    settings = load("claude", ClaudeSettings).model_copy(update={"offline": False})
    async with Claude(settings, on_trace=traces.append) as claude:
        for _ in range(times):
            for number, one in enumerate(questions):
                done = await ask(claude, traces, made_up, one)
                every += done.traces
                tried[number].append(done)
                if sum(trace.usd for trace in every) > MOST_USD:
                    sys.exit(f"It has cost more than ${MOST_USD}.")
    for number, one in enumerate(questions):
        answers = tried[number]
        good = sum(not done.wrong for done in answers)
        print(f"{good} of {times}  {one.about}: {one.words}")
        for done in answers:
            seconds = f"{done.first:.1f} s, {done.all:.1f} s" if done.first else "silent"
            print(f"    {seconds}  {done.answered.kind}: {done.answered.text}  {'; '.join(done.wrong)}")
            for tool in (tool for trace in done.traces for tool in trace.tools):
                print(f"        {tool.tool}: {tool.input} {tool.problem}")
    always = sum(all(not done.wrong for done in answers) for answers in tried.values())
    good = sum(not done.wrong for answers in tried.values() for done in answers)
    print(f"\n{always} of {len(questions)} questions passed all {times} times")
    print(f"{good} of {len(questions) * times} answers were good")
    tokens = [trace.tokens for trace in every if trace.job == "answer"]
    read = sum(one.cache_read for one in tokens)
    print(f"{read / sum(one.cache_read + one.cache_write + one.input for one in tokens):.0%} of the input was cached")
    print(f"{', '.join(sorted({trace.prompt for trace in every}))}, ${sum(trace.usd for trace in every):.3f}")


if __name__ == "__main__":
    number = next((int(word) for word in sys.argv[1:] if word.isdigit()), 3)
    asyncio.run(main(number, next((word for word in sys.argv[1:] if not word.isdigit()), None)))
