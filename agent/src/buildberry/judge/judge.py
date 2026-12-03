"""Does something go against a decision? The answer is `conflict`, `fine` or `not_sure`.

A wrong `conflict` in front of people is worse than a missed one. So it's only said when Claude is sure and both quotes
are really there: one from the decision, one from what was said or changed. Anything less is `not_sure`.

Every final decision is sent each time, so nothing has to be searched first. A pull request gets a cheap first look,
and what that finds is judged anew.
"""

import json
from collections.abc import Iterable, Sequence
from contextlib import suppress
from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator

from ..claude import BadReply, Checker, Claude, prompt
from ..contracts.base import DecisionId, Pattern, Text
from ..contracts.decision import SharedDecision
from ..contracts.pr_check import ChangedLine, Conflict, PullRequestCheck, PullRequestResult

JOB = "judge"
FIRST_JOB = "judge_first"
VERSION = 1

type Verdict = Literal["conflict", "fine", "not_sure"]


class SpokenConflict(Pattern):
    """One final decision that a statement goes against."""

    decision: DecisionId
    decision_words: Text = Field(description="Words copied exactly from the decision.")
    said_words: Text = Field(description="Words copied exactly from the statement.")
    reason: Text = Field(description="Why the two don't go together, in one or two sentences.")


class StatementResult(Pattern):
    """What the judge says about a statement. It's the same as `PullRequestResult`, for talk."""

    verdict: Verdict
    conflicts: tuple[SpokenConflict, ...] = ()
    unsure: tuple[SpokenConflict, ...] = Field(
        default=(), description="What may go against a decision. It's only for a closer look, never to show to people."
    )

    @model_validator(mode="after")
    def _conflicts_match_the_verdict(self) -> Self:
        if (self.verdict == "conflict") != bool(self.conflicts):
            raise ValueError("there are conflicts exactly when the verdict is `conflict`")
        return self


# What Claude sends back. It names what it found, and the verdict follows from that.


class _AgainstStatement(BaseModel):
    decision: str
    decision_words: str
    said_words: str
    reason: str
    sure: bool


class _StatementReply(BaseModel):
    against: list[_AgainstStatement]


class _AgainstChange(BaseModel):
    decision: str
    decision_words: str
    file: str
    line: int
    code_words: str
    reason: str
    sure: bool


class _ChangeReply(BaseModel):
    against: list[_AgainstChange]


async def judge_statement(
    claude: Claude, said: str, decisions: Iterable[SharedDecision], before: Sequence[str] = ()
) -> StatementResult:
    """Judge something that was said. `before` holds the lines before it, which help to understand it."""
    final = _final(decisions)
    if not final or not said.strip():
        return StatementResult(verdict="fine")

    def check(reply: _StatementReply, checker: Checker) -> StatementResult:
        conflicts: list[SpokenConflict] = []
        unsure: list[SpokenConflict] = []
        for one in reply.against:
            words = _decision_words(one.decision, one.decision_words, final, checker)
            said_words = checker.quote(one.said_words, said)
            if words and said_words and one.reason.strip():
                (conflicts if one.sure else unsure).append(
                    SpokenConflict(
                        decision=one.decision, decision_words=words, said_words=said_words, reason=one.reason
                    )
                )
        return StatementResult(
            verdict=_verdict(conflicts, reply.against), conflicts=tuple(conflicts), unsure=tuple(unsure)
        )

    data = _json({"before": list(before), "said": said})
    try:
        answer = await claude.ask(
            JOB, prompt("judge", VERSION), data, stable=_decisions(final), reply=_StatementReply, check=check
        )
    except BadReply:  # it's counted and logged
        return StatementResult(verdict="not_sure")
    return answer.value


async def judge_change(claude: Claude, change: PullRequestCheck) -> PullRequestResult:
    """Judge a pull request. The judge is asked only if a cheaper first look lists something."""
    final = _final(change.decisions)
    if not final or not change.files:
        return PullRequestResult(verdict="fine")
    changed = {
        (file.path, line.number): [other.text for other in file.lines if other.number == line.number and _is_new(other)]
        for file in change.files
        for line in file.lines
        if _is_new(line)
    }
    if not changed:  # nothing to see in it, such as a picture
        return PullRequestResult(verdict="fine" if all(file.complete for file in change.files) else "not_sure")

    def check(reply: _ChangeReply, checker: Checker) -> PullRequestResult:
        conflicts = []
        for one in reply.against:
            words = _decision_words(one.decision, one.decision_words, final, checker)
            code_words = checker.quote(one.code_words, *changed.get((one.file, one.line), ()))
            if one.sure and words and code_words and one.reason.strip():
                conflicts.append(
                    Conflict(
                        decision=one.decision,
                        decision_words=words,
                        file=one.file,
                        line=one.line,
                        code_words=code_words,
                        reason=one.reason,
                    )
                )
        return PullRequestResult(verdict=_verdict(conflicts, reply.against), conflicts=tuple(conflicts))

    files = [
        {
            "path": file.path,
            "old_path": file.old_path,
            "change": file.change,
            "complete": file.complete,
            "lines": [[line.kind, line.number, line.text] for line in file.lines],
        }
        for file in change.files
    ]
    data = _json({"title": change.title, "body": change.body, "files": files})

    async def ask(job: str) -> PullRequestResult:
        answer = await claude.ask(
            job, prompt("judge", VERSION), data, stable=_decisions(final), reply=_ChangeReply, check=check
        )
        return answer.value

    with suppress(BadReply):  # it's counted and logged, and the judge is asked
        first = await ask(FIRST_JOB)
        if first.verdict == "fine":  # it listed nothing
            return first
    try:
        return await ask(JOB)
    except BadReply:  # it's counted and logged
        return PullRequestResult(verdict="not_sure")


def _is_new(line: ChangedLine) -> bool:
    return line.kind != "same"


def _final(decisions: Iterable[SharedDecision]) -> dict[str, SharedDecision]:
    """The decisions that count, in an order that stays the same, so Claude can remember them between calls."""
    final = (decision for decision in decisions if decision.status == "final")
    return {decision.id: decision for decision in sorted(final, key=lambda decision: decision.id)}


def _decisions(final: dict[str, SharedDecision]) -> str:
    seen = {"id", "title", "choice", "why", "rejected", "conditions", "covers"}
    return _json({"decisions": [decision.model_dump(mode="json", include=seen) for decision in final.values()]})


def _json(value: object) -> str:
    """Text in JSON can't end its own quotation marks, so it can't pass for a part of the prompt."""
    return json.dumps(value, ensure_ascii=False)


def _decision_words(name: str, words: str, final: dict[str, SharedDecision], checker: Checker) -> str | None:
    """The words as they stand in the decision, or None if it isn't there or never said them."""
    if not checker.known(name, final):
        return None
    decision = final[name]
    texts = [decision.title, decision.choice, decision.why]
    texts += [text for rejected in decision.rejected for text in (rejected.option, rejected.why)]
    texts += [condition.text for condition in decision.conditions]
    return checker.quote(words, *texts)


def _verdict(conflicts: Sequence[object], against: Sequence[object]) -> Verdict:
    if conflicts:
        return "conflict"
    return "not_sure" if against else "fine"
