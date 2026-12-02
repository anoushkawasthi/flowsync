"""Plays made-up meetings to the agent, and shows when its hand goes up.

uv run python -m buildberry.hand                     both test dialogues, with the saved replies, for free
uv run python -m buildberry.hand tests/hand/*.json   other made-up meetings
uv run python -m buildberry.hand --real              with real calls, which are paid for
uv run python -m buildberry.hand --real --save       the same, and the replies are saved for the next time
uv run python -m buildberry.hand --real --in-time    at real speed, to see how long the hand takes
"""

import asyncio
import logging
import sys
from pathlib import Path
from statistics import median

from ..claude import Claude, Trace
from ..claude.options import ClaudeSettings
from ..hearing.dialogue import VERSIONS
from ..settings import load
from .play import Talk, play, report, talk_in, test_dialogue


async def main(talks: list[Talk], real: bool, save: bool, in_time: bool) -> None:
    settings = load("claude", ClaudeSettings).model_copy(update={"offline": not real})
    for talk in talks:
        traces: list[Trace] = []
        async with Claude(settings, replies=talk.replies, save=save, on_trace=traces.append) as claude:
            print(report(await play(claude, talk, in_time)), flush=True)
        for job in ("judge", "hand"):
            if of_job := [trace for trace in traces if trace.job == job]:
                times = [trace.ms for trace in of_job]
                print(
                    f"  {job}: {len(of_job)} calls, half of them under {median(times) / 1000:.1f} s, the slowest "
                    f"{max(times) / 1000:.1f} s, {sum(trace.outcome != 'ok' for trace in of_job)} not usable, "
                    f"${sum(trace.usd for trace in of_job):.4f}"
                )


if __name__ == "__main__":
    asked = sys.argv[1:]
    if "-v" in asked:
        logging.basicConfig(level=logging.INFO, format="%(message)s")
        logging.getLogger("httpx2").setLevel(logging.WARNING)
    files = [talk_in(Path(one)) for one in asked if one.endswith(".json")]
    chosen = files or [test_dialogue(version) for version in VERSIONS]
    asyncio.run(main(chosen, "--real" in asked, "--save" in asked, "--in-time" in asked))
