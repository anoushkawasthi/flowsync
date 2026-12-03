"""What's picked for a job, with replies that Claude really gave."""

import pytest

from buildberry.claude import Claude
from buildberry.claude.options import ClaudeSettings
from buildberry.settings import load
from buildberry.tracker.choose import choose

from .cases import CASES, LISTS, replies


@pytest.mark.parametrize("name", CASES)
async def test_choose(name: str) -> None:
    given, right = CASES[name]
    settings = load("claude", ClaudeSettings).model_copy(update={"offline": True})
    async with Claude(settings, replies=replies()) as claude:
        assert await choose(claude, given, LISTS) == right
