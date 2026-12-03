"""The test dialogue from talk to records, with the replies that Claude gave to it once."""

from typing import TYPE_CHECKING

import pytest

from buildberry.claude import Claude, Trace, find_quote
from buildberry.claude.options import ClaudeSettings
from buildberry.hearing.dialogue import VERSIONS, dialogue
from buildberry.notes import follow
from buildberry.notes.dialogue import compare, play, replies_to
from buildberry.settings import load

if TYPE_CHECKING:
    from buildberry.hearing.dialogue import Version

MISTAKES: "dict[Version, dict[str, tuple[str, ...]]]" = {
    "corrected": {
        "sessions-in-postgres": ("rejected: Redis, JWT",),
        "rate-limit": ("nobody was asked about it",),
        "index-on-user-id": ("nobody was asked about it",),
    },
    "not_corrected": {},
}
"""What's wrong in the saved replies. Rate limiting stayed an option, the index became a job that nobody has, and the
record about sessions has JWT as rejected too."""


@pytest.mark.parametrize("version", VERSIONS)
async def test_the_talk_becomes_the_board_and_its_records(version: "Version", monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(follow, "TOGETHER", 0.1)  # the records were written with everything that came with a question
    traces: list[Trace] = []
    settings = load("claude", ClaudeSettings).model_copy(update={"offline": True})
    async with Claude(settings, replies=replies_to(version), on_trace=traces.append) as claude:
        played = await play(claude, version)
    assert {trace.outcome for trace in traces} == {"ok"}, "if what Claude is asked has changed, save new replies"

    assert {found.expected.name: found.problems for found in compare(played) if found.problems} == MISTAKES[version]

    said = {line.id: line.text for line in dialogue(version).lines}
    assert all(card.lines and {*card.lines} <= said.keys() for card in played.board.cards)
    for record in played.records.values():
        moment = record.private.moment
        assert moment is not None
        assert any(find_quote(moment.words, text) for text in said.values())
        assert record.private.confirmed_by is None, "nobody said who tapped"
    assert all(later - earlier >= 5000 for earlier, later in zip(played.batches, played.batches[1:], strict=False))
