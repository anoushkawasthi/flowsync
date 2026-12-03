"""Show what Claude was asked, what went wrong and what it cost."""

from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from statistics import median
from typing import Annotated

import typer

from buildberry.claude import limit, trace
from buildberry.claude.options import ClaudeSettings
from buildberry.claude.trace import Outcome, Trace
from buildberry.settings import load

PROBLEMS: dict[Outcome, str] = {
    "bad_pattern": "didn't fit the pattern",
    "cut_short": "cut short",
    "refused": "refused",
    "failed": "no answer",
    "interrupted": "interrupted",
    "over_limit": "not sent, over the limit",
    "bad_check": "broke our check",
    "no_saved_reply": "no saved reply",
}


def _summary(traces: list[Trace]) -> str:
    outcomes = Counter(one.outcome for one in traces)
    dropped = Counter(lost.kind for one in traces for lost in one.dropped)
    parts = [f"{len(traces)} calls", f"{outcomes['ok']} good"]
    parts += [f"{outcomes[outcome]} {words}" for outcome, words in PROBLEMS.items() if outcomes[outcome]]
    parts += [f"{dropped[kind]} {kind}s that don't exist" for kind in ("id", "quote", "site") if dropped[kind]]
    tried = Counter(use.tool for one in traces for use in one.tools)
    failed = Counter(use.tool for one in traces for use in one.tools if use.problem)
    parts += [f"{failed[tool]} of {tried[tool]} uses of {tool} failed" for tool in sorted(failed)]
    if times := [one.ms for one in traces if one.outcome == "ok"]:
        parts.append(f"half under {median(times) / 1000:.1f} s")
    parts.append(f"${sum(one.usd for one in traces):.4f}")
    return ", ".join(parts)


def run(
    which: Annotated[str, typer.Argument(help="The ID of one trace, to see all of it.")] = "",
    days: Annotated[int, typer.Option(min=1, help="How many days to look back, with today as the first.")] = 7,
    problems: Annotated[bool, typer.Option("--problems", help="List every call that went wrong.")] = False,
) -> None:
    if which:
        for one in trace.read():
            if one.id == which:
                print(one.model_dump_json(indent=2))
                return
        raise SystemExit(f"There's no trace {which}.")

    groups = defaultdict(list)
    since = datetime.now(UTC).date() - timedelta(days=days - 1)
    for one in trace.read(since):
        groups[one.job, one.prompt, one.model or one.asked_model, "offline" if one.offline else one.use].append(one)
    if not groups:
        print(f"No calls since {since}.")
    for group, traces in sorted(groups.items()):
        print(f"{' · '.join(group)}: {_summary(traces)}")
        for one in traces:
            failed = [f"{use.tool} {use.input!r}: {use.problem}" for use in one.tools if use.problem]
            if problems and (one.outcome != "ok" or one.dropped or failed):
                lost = "; ".join([*(f"{lost.kind} {lost.value!r}" for lost in one.dropped), *failed])
                print(f"  {one.id} {one.at:%Y-%m-%d %H:%M} {PROBLEMS.get(one.outcome, 'ok')} {one.problem or lost}")

    print("\nMoney")
    settings = load("claude", ClaudeSettings)
    for use in limit.USES:
        money = limit.counter(settings, use).money()
        print(f"  {use}: ${money.spent_usd:.2f} of ${money.limit_usd:g} spent, {money.state.replace('_', ' ')}")
