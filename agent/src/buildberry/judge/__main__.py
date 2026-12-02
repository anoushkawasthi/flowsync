"""Runs the judge on the hand-written cases, and counts what it gets right and wrong.

uv run python -m buildberry.judge              with the saved replies, for free
uv run python -m buildberry.judge --real       with real calls, which are paid for and saved for the next time
"""

import asyncio
import sys
from statistics import median

from ..claude import Claude, Trace
from ..claude.options import ClaudeSettings
from ..settings import load
from .cases import Result, load_cases, run, table


async def main(real: bool) -> None:
    traces: list[Trace] = []
    settings = load("claude", ClaudeSettings).model_copy(update={"offline": not real})
    async with Claude(settings, save=real, on_trace=traces.append) as claude:
        results: list[Result] = await run(claude, load_cases())
    print(table(results))
    times = [trace.ms for trace in traces]
    models = sorted({trace.model or "no reply" for trace in traces})
    print(
        f"\nModel: {', '.join(models)}. Calls: {len(traces)}. IDs and quotes that don't exist: "
        f"{sum(len(trace.dropped) for trace in traces)}. Replies that couldn't be used: "
        f"{sum(trace.outcome != 'ok' for trace in traces)}."
    )
    if real:
        money = claude.counter.money()
        print(f"Cost: ${sum(trace.usd for trace in traces):.4f}. Left for {money.use}: ${money.left_usd:.2f}.")
        print(f"Half of the calls took under {median(times) / 1000:.1f} s, the slowest {max(times) / 1000:.1f} s.")


if __name__ == "__main__":
    asyncio.run(main("--real" in sys.argv[1:]))
