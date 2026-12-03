from collections import deque
from collections.abc import Mapping
from dataclasses import replace
from functools import partial
from pathlib import Path
from time import monotonic
from typing import Annotated, Any

from pydantic import Field, StringConstraints, ValidationError

from ..answer import open_lookups
from ..answer.reply import first_sentences
from ..brand import brand
from ..claude import Checker, Claude, ClaudeError, Tool, prompt
from ..contracts.base import PageId, Pattern
from ..contracts.decision import DecisionRecord
from ..lookups import jobs
from ..lookups.progress import ProgressAsked
from ..notes.words import as_json
from ..settings import SettingsError

type Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
type AnswerText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200)]


class Turn(Pattern):
    question: Question
    answer: AnswerText


class Asked(Pattern):
    page: PageId
    question: Question
    history: tuple[Turn, ...] = Field(default=(), max_length=3)


class Reply(Pattern):
    text: AnswerText
    decision_ids: tuple[str, ...]


class AskLimited(Exception):
    pass


class AskUnavailable(Exception):
    pass


class _Decisions(Pattern):
    pass


class Desk:
    def __init__(self, folder: Path | None = None) -> None:
        self._folder = folder
        self._asking: set[str] = set()
        self._asked: deque[float] = deque()

    async def ask(self, asked: Asked, records: Mapping[str, DecisionRecord]) -> Reply:
        if asked.page in self._asking:
            raise AskLimited("One question at a time. Wait for the answer before asking again.")
        now = monotonic()
        while self._asked and self._asked[0] <= now - 60:
            self._asked.popleft()
        if len(self._asked) >= 10:
            raise AskLimited("Too many questions right now. Try again in a minute.")

        self._asked.append(now)
        self._asking.add(asked.page)
        try:
            return await _answer(asked, records, self._folder)
        except (ClaudeError, SettingsError, ValidationError) as error:
            raise AskUnavailable(f"{brand().agent.name} can't answer right now. Try again.") from error
        finally:
            self._asking.remove(asked.page)


async def _answer(asked: Asked, records: Mapping[str, DecisionRecord], folder: Path | None) -> Reply:
    async def decisions(_: _Decisions) -> str:
        return as_json([record.shared.model_dump(mode="json") for record in reversed(tuple(records.values()))])

    def check(text: str, checker: Checker) -> Reply:
        reply = Reply.model_validate_json(text)
        ids = tuple(one for one in dict.fromkeys(reply.decision_ids) if checker.known(one, records))
        text = "\n".join(reply.text.splitlines()[:4]) if reply.text.startswith("- ") else first_sentences(reply.text, 4)
        return Reply(text=text, decision_ids=ids)

    page_prompt = prompt("desk", 1)
    instructions = replace(page_prompt, text=page_prompt.text.replace("{agent}", brand().agent.name))
    data = asked.model_dump_json(exclude={"page"})
    async with Claude() as claude, open_lookups() as lookups:
        tools: list[Tool[Any]] = [
            Tool("saved_decisions", "Read the project's saved decisions, newest first.", _Decisions, decisions, 2),
            Tool(
                "saved_jobs",
                "Read saved jobs from all meetings, optionally for one person.",
                jobs.JobsAsked,
                partial(jobs.run, folder=folder),
                5,
            ),
        ]
        if lookups.progress is not None:
            tools.append(
                Tool(
                    "progress", "Read recent progress in the configured repository.", ProgressAsked, lookups.progress, 5
                )
            )
        return (await claude.ask_with_tools("desk", instructions, data, tools=tools, reply=Reply, check=check)).value
