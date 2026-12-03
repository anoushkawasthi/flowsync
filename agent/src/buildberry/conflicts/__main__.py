"""Compares the made-up pairs of decisions, and counts how often the board would ask rightly and wrongly.

uv run python -m buildberry.conflicts              with the saved replies, for free
uv run python -m buildberry.conflicts --real       with real calls, which are paid for and saved for the next time
"""

import asyncio
import sys
from statistics import median

from ..claude import Claude, Trace
from ..claude.options import ClaudeSettings
from ..settings import load
from .cases import load_pairs, run, table


async def main(real: bool) -> None:
    traces: list[Trace] = []
    settings = load("claude", ClaudeSettings).model_copy(update={"offline": not real})
    async with Claude(settings, save=real, on_trace=traces.append) as claude:
        print(table(await run(claude, load_pairs())))
    if real:
        times = [trace.ms / 1000 for trace in traces]
        print(f"\n{len(traces)} calls for ${sum(trace.usd for trace in traces):.4f}.")
        print(f"Half of them took under {median(times):.1f} s, the slowest {max(times):.1f} s.")


if __name__ == "__main__":
    asyncio.run(main("--real" in sys.argv[1:]))
