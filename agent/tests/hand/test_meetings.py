"""Made-up meetings from talk to hand, with the replies that Claude gave to them once."""

from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from buildberry.claude import Claude, Trace
from buildberry.claude.options import ClaudeSettings
from buildberry.hand.play import Played, play, talk_in, the_dialogue
from buildberry.settings import load

if TYPE_CHECKING:
    from buildberry.hand.play import Talk

FILES = sorted(Path(__file__).parent.glob("*.json"))


async def played(talk: "Talk") -> Played:
    traces: list[Trace] = []
    settings = load("claude", ClaudeSettings).model_copy(update={"offline": True})
    async with Claude(settings, replies=talk.replies, on_trace=traces.append) as claude:
        result = await play(claude, talk)
    assert {trace.outcome for trace in traces} == {"ok"}, "if what Claude is asked has changed, save new replies"
    return result


async def test_no_hand_when_the_team_corrects_itself() -> None:
    assert (await played(the_dialogue("corrected"))).raised == []


async def test_one_hand_about_redis_when_nobody_notices() -> None:
    (raised,) = (await played(the_dialogue("not_corrected"))).raised
    assert raised.hand.record == "decision-sessions-in-postgres"
    assert "Redis" in raised.hand.sentence
    assert raised.hand.lines == ("line-21", "line-22")


@pytest.mark.parametrize("path", FILES, ids=[path.stem for path in FILES])
async def test_one_hand_for_the_one_conflict_in_other_meetings(path: Path) -> None:
    result = await played(talk_in(path))
    assert (result.right is not None, result.wrong) == (True, [])
