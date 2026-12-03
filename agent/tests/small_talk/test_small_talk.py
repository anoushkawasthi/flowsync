"""The made-up meeting with a lot of small talk, with saved replies and no network."""

from pathlib import Path

import pytest

from buildberry.claude import Claude
from buildberry.claude.options import ClaudeSettings
from buildberry.scores import again
from buildberry.settings import load

from .play import extra_cards, play, small_talk


async def test_only_what_is_for_the_project_gets_a_card(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("BUILDBERRY_DATA", str(tmp_path))
    one = small_talk()
    settings = load("claude", ClaudeSettings).model_copy(update={"offline": True})
    bill = again.Bill(most_usd=0, tries=settings.tries)
    async with Claude(settings, replies=one.replies, on_trace=bill.add) as claude:
        held, counted = await play(claude, bill, one)

    found = counted.numbers
    assert extra_cards(held, one.form) == []
    assert (found.finals_found, found.jobs_found, found.ideas_found, found.opens_found) == (2, 2, 1, 1)
    assert (found.finals_nobody_made, found.jobs_nobody_has, found.uncalled) == (0, 0, 0)
    assert found.calls_answered == found.calls

    no_record = [answer.question for answer in held.answers if "koi record" in answer.text]
    assert len(no_record) == 1 and "logo" in no_record[0], "only a question about a decision can have no record"
