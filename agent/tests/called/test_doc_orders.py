"""What people mean when they speak of the planning doc, as Claude judged it once."""

import pytest

from buildberry.claude import Claude, Trace
from buildberry.claude.options import ClaudeSettings
from buildberry.settings import load

from .doc_orders import DocOrder, doc_orders, try_out
from .follow_ups import replies


@pytest.mark.parametrize("one", doc_orders(), ids=lambda one: one.words)
async def test_only_what_is_ordered_goes_into_the_doc(one: DocOrder) -> None:
    traces: list[Trace] = []
    settings = load("claude", ClaudeSettings).model_copy(update={"offline": True})
    async with Claude(settings, replies=replies(), on_trace=traces.append) as claude:
        came = await try_out(claude, one)
    assert {trace.outcome for trace in traces} == {"ok"}, "if what Claude is asked has changed, save new replies"
    assert came.is_right_for(one), came
