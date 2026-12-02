"""The judge's hand-written cases, and the count of what it gets right and wrong."""

import asyncio
import tomllib
from collections import Counter
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, TypeAdapter

from ...claude import Claude
from ...contracts.decision import SharedDecision
from ...contracts.pr_check import ChangedFile, ChangedLine, Conflict, PullRequestCheck
from ..judge import SpokenConflict, judge_change, judge_statement

FOLDER = Path(__file__).parent
AT_ONCE = 4

type Verdict = Literal["conflict", "fine", "not_sure"]
VERDICTS: tuple[Verdict, ...] = get_args(Verdict.__value__)


class _File(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str
    change: Literal["added", "changed", "removed"] = "changed"
    start: int
    incomplete: bool = False
    lines: str

    def changed_file(self) -> ChangedFile:
        old = new = self.start
        lines = []
        for line in self.lines.strip("\n").split("\n"):
            mark, text = line[:1] or " ", line[1:]
            if mark == "+":
                lines.append(ChangedLine(kind="added", number=new, text=text))
            elif mark == "-":
                lines.append(ChangedLine(kind="removed", number=old, text=text))
            else:
                lines.append(ChangedLine(kind="same", number=new, text=text))
            old += mark != "+"
            new += mark != "-"
        return ChangedFile(path=self.path, change=self.change, lines=tuple(lines), complete=not self.incomplete)


class Case(BaseModel):
    """One statement (`said`) or one code change (`files`), and the right answer."""

    model_config = ConfigDict(extra="forbid")

    name: str
    expect: Verdict
    against: str | None = None
    said: str | None = None
    before: tuple[str, ...] = ()
    title: str = ""
    body: str = ""
    files: tuple[_File, ...] = ()

    @property
    def kind(self) -> Literal["statement", "change"]:
        return "change" if self.said is None else "statement"


class Result(BaseModel):
    case: Case
    verdict: Verdict
    against: tuple[str, ...]

    @property
    def right(self) -> bool:
        """The right verdict, and for a conflict the right decision and no other."""
        return self.verdict == self.case.expect and self.against == ((self.case.against,) if self.case.against else ())


def decisions() -> tuple[SharedDecision, ...]:
    text = (FOLDER / "decisions.json").read_text(encoding="utf-8")
    return TypeAdapter(tuple[SharedDecision, ...]).validate_json(text)


def load_cases() -> list[Case]:
    cases: list[dict[str, Any]] = []
    for file in ("statements.toml", "changes.toml"):
        cases += tomllib.loads((FOLDER / file).read_text(encoding="utf-8"))["case"]
    return [Case.model_validate(case) for case in cases]


def _names(conflicts: Iterable[Conflict | SpokenConflict]) -> tuple[str, ...]:
    return tuple(sorted({conflict.decision for conflict in conflicts}))


async def judge(claude: Claude, case: Case) -> Result:
    if case.said is not None:
        said = await judge_statement(claude, case.said, decisions(), case.before)
        return Result(case=case, verdict=said.verdict, against=_names(said.conflicts))
    change = PullRequestCheck(
        repo="example/tasks",
        number=1,
        title=case.title,
        body=case.body,
        base="a" * 40,
        head="b" * 40,
        files=tuple(file.changed_file() for file in case.files),
        decisions=decisions(),
    )
    found = await judge_change(claude, change)
    return Result(case=case, verdict=found.verdict, against=_names(found.conflicts))


async def run(claude: Claude, cases: Sequence[Case]) -> list[Result]:
    few = asyncio.Semaphore(AT_ONCE)

    async def one(case: Case) -> Result:
        async with few:
            return await judge(claude, case)

    return list(await asyncio.gather(*map(one, cases)))


def table(results: Sequence[Result]) -> str:
    """The counts, and every mistake by name."""
    lines = []
    for kind in ("statement", "change"):
        these = [result for result in results if result.case.kind == kind]
        counts = Counter((result.case.expect, result.verdict) for result in these)
        lines += [
            f"{len(these)} {kind}s, {sum(result.right for result in these)} right",
            "",
            "| Should be | conflict | fine | not_sure |",
            "|---|---|---|---|",
            *(
                f"| {expect} | " + " | ".join(str(counts[expect, got]) for got in VERDICTS) + " |"
                for expect in VERDICTS
            ),
            "",
        ]
    wrong = [result for result in results if not result.right]
    lines.append(f"Mistakes: {len(wrong)}")
    for result in wrong:
        expected = " ".join(filter(None, (result.case.expect, result.case.against)))
        got = " ".join((result.verdict, *result.against))
        lines.append(f"- {result.case.kind} `{result.case.name}`: should be {expected}, was {got}")
    return "\n".join(lines)
