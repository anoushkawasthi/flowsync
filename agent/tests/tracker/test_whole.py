"""The sheet after the made-up meeting that goes through all the parts."""

import asyncio
from pathlib import Path
from typing import TYPE_CHECKING

from buildberry.bus import Bus
from buildberry.claude import Claude
from buildberry.claude.options import ClaudeSettings
from buildberry.settings import load
from buildberry.tracker import part

from ..whole import play as whole
from .cases import replies

if TYPE_CHECKING:
    from .conftest import Google


async def test_the_sheet_after_a_whole_meeting(google: "Google", tmp_path: Path) -> None:
    settings = load("claude", ClaudeSettings).model_copy(update={"offline": True})
    async with Claude(settings, replies=whole.replies()) as claude:
        played = await whole.play(claude, tmp_path)
    running = asyncio.create_task(part.run(Bus(), lambda: Claude(settings, replies=replies())))
    async with asyncio.timeout(20):
        while len(google.decisions) < len(played.records):  # noqa: ASYNC110
            await asyncio.sleep(0.05)
    await asyncio.sleep(0.5)
    running.cancel()
    await asyncio.gather(running, return_exceptions=True)

    rows = google.jobs
    said = {row["Task"]: (row["Assigned to"], row["Due date"]) for row in rows}
    assert said["Build the booking screen"] == ("Kunal", {"day": "2026-12-06"})
    assert said["Make the demo video"] == ("Farhan", {"day": "2026-12-07"})
    jobs = [card for card in played.board.board.cards if card.kind == "job" and not card.withdrawn]
    assert said == {job.text: (job.owner or "", {"day": job.due.isoformat()} if job.due else "") for job in jobs}
    for row in rows:
        assert row["Done"] is False
        assert not any(row[head] for head in ("Product", "Team", "Priority", "Date delivered"))  # nobody said one
        assert row["Remarks"].startswith("3 Dec 2026, 15:") and "Saath Chalo" in row["Remarks"]
    assert {row["ID"] for row in google.decisions} == set(played.records)
