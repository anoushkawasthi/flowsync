"""Plays the test dialogue to the agent, and shows what it answers and does.

uv run python -m buildberry.called                with the saved replies, for free
uv run python -m buildberry.called --real         with real calls, which are paid for
uv run python -m buildberry.called --real --save  the same, and the replies are saved for the next time

Add `not_corrected` for the version in which the team doesn't notice that it goes against a decision.
"""

import asyncio
import sys

from ..claude import Claude, Trace
from ..claude.options import ClaudeSettings
from ..hearing.dialogue import Version
from ..notes.dialogue import replies_to
from ..settings import load
from .dialogue import play, report


async def main(version: Version, real: bool, save: bool) -> None:
    traces: list[Trace] = []
    settings = load("claude", ClaudeSettings).model_copy(update={"offline": not real})
    async with Claude(settings, replies=replies_to(version), save=save, on_trace=traces.append) as claude:
        print(report(await play(claude, version)))
    for trace in traces:
        print(f"{trace.job}: {trace.outcome}, first word {trace.first_ms} ms, all {trace.ms} ms, ${trace.usd:.4f}")


if __name__ == "__main__":
    asked = sys.argv[1:]
    asyncio.run(
        main("not_corrected" if "not_corrected" in asked else "corrected", "--real" in asked, "--save" in asked)
    )
