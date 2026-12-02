"""The test dialogue from talk to answers, with the replies that Claude gave to it once."""

from typing import TYPE_CHECKING

import pytest

from buildberry.called.calls import Calls, called_settings
from buildberry.called.dialogue import decisions, play
from buildberry.claude import Claude, Trace
from buildberry.claude.options import ClaudeSettings
from buildberry.hearing.dialogue import VERSIONS, dialogue, lines_of
from buildberry.notes.dialogue import replies_to
from buildberry.settings import load

if TYPE_CHECKING:
    from buildberry.hearing.dialogue import Version


@pytest.mark.parametrize("version", VERSIONS)
async def test_it_answers_exactly_the_calls(version: "Version") -> None:
    traces: list[Trace] = []
    settings = load("claude", ClaudeSettings).model_copy(update={"offline": True})
    async with Claude(settings, replies=replies_to(version), on_trace=traces.append) as claude:
        played = await play(claude, version)
    assert {trace.outcome for trace in traces} == {"ok"}, "if what Claude is asked has changed, save new replies"

    expected = dialogue(version).answers.calls
    asked = [answer.question or "" for _, answer in played.answers]
    said = {line.id: line.text for line in dialogue(version).lines}
    assert len(asked) == len(expected) == (3 if version == "corrected" else 2)
    assert all(words in said[call.line] for words, call in zip(asked, expected, strict=True))

    records = {f"decision-{card.name}" for card in decisions(version)}
    for (_, answer), call in zip(played.answers, expected, strict=True):
        assert answer.records == ((f"decision-{call.about}",) if call.kind == "question" else ())
        assert set(answer.records) <= records
        assert answer.text == "".join(played.pieces[answer.id])
        assert answer.text.isascii()

    (job,) = [card for card in played.board.cards if card.kind == "job"]
    assert (job.owner, job.lines, job.author.kind) == ("Meera", ("line-20",), "person")


@pytest.mark.parametrize("version", VERSIONS)
def test_no_other_line_speaks_to_it(version: "Version") -> None:
    calls = Calls(called_settings())
    heard = [line.id for line in lines_of(version) if calls.hear(line).call]
    assert heard == [call.line for call in dialogue(version).answers.calls]
