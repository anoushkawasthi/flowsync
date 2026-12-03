"""Runs the notes on the test dialogue, and shows what they get right and wrong.

uv run python -m buildberry.notes                with the saved replies, for free
uv run python -m buildberry.notes --real         with real calls, which are paid for
uv run python -m buildberry.notes --real --save  the same, and the replies are saved for the next time

Add `not_corrected` for the version in which the team doesn't notice that it goes against a decision.
"""

import asyncio
import sys
from statistics import median

from ..claude import Claude, Trace
from ..claude.options import ClaudeSettings
from ..hearing.dialogue import Version
from ..settings import load
from .dialogue import play, replies_to, report


async def main(version: Version, real: bool, save: bool) -> None:
    traces: list[Trace] = []
    settings = load("claude", ClaudeSettings).model_copy(update={"offline": not real})
    async with Claude(settings, replies=replies_to(version), save=save, on_trace=traces.append) as claude:
        print(report(await play(claude, version)))
    for job in ("notes", "record"):
        of_job = [trace for trace in traces if trace.job == job]
        if of_job:
            print(
                f"{job}: {len(of_job)} calls to {', '.join(sorted({trace.model or 'nobody' for trace in of_job}))}, "
                f"${sum(trace.usd for trace in of_job):.4f}, half of them under "
                f"{median(trace.ms for trace in of_job) / 1000:.1f} s, the slowest "
                f"{max(trace.ms for trace in of_job) / 1000:.1f} s, "
                f"{sum(trace.outcome != 'ok' for trace in of_job)} unusable, "
                f"{sum(len(trace.dropped) for trace in of_job)} IDs or quotes that don't exist"
            )


if __name__ == "__main__":
    asked = sys.argv[1:]
    asyncio.run(
        main("not_corrected" if "not_corrected" in asked else "corrected", "--real" in asked, "--save" in asked)
    )
