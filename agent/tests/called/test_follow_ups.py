"""Who is meant by words without the agent's name, right after its answer, as Claude judged it once."""

import pytest

from buildberry.claude import Claude, Trace
from buildberry.claude.options import ClaudeSettings
from buildberry.settings import load

from .follow_ups import FollowUp, follow_ups, judge, replies


@pytest.mark.parametrize("one", list(follow_ups()), ids=lambda one: one.words)
async def test_it_only_answers_what_is_put_to_it(one: FollowUp) -> None:
    traces: list[Trace] = []
    settings = load("claude", ClaudeSettings).model_copy(update={"offline": True})
    async with Claude(settings, replies=replies(), on_trace=traces.append) as claude:
        assert await judge(claude, one) == one.for_it
    assert {trace.outcome for trace in traces} == {"ok"}, "if what Claude is asked has changed, save new replies"
