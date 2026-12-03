"""The test dialogue, from a tap on "Final" to the file in the project's repo."""

import asyncio
import time
from typing import TYPE_CHECKING

import pytest

from buildberry.bus import Bus
from buildberry.claude import Claude
from buildberry.claude.options import ClaudeSettings
from buildberry.contracts.decision import SharedDecision
from buildberry.contracts.events import AnswerFinal
from buildberry.contracts.inside import RecordSaved
from buildberry.hearing.dialogue import dialogue, lines_of
from buildberry.hub.state import State
from buildberry.hub.store import Store
from buildberry.notes import dialogue as player
from buildberry.notes import follow
from buildberry.notes.dialogue import _meeting, _play, replies_to
from buildberry.publish import part, publisher
from buildberry.settings import load

from .conftest import until

if TYPE_CHECKING:
    from .conftest import Project

TOGETHER = 2.0


async def test_a_tap_puts_the_decision_into_the_repo(project: "Project", monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(publisher, "TOGETHER", TOGETHER)
    monkeypatch.setattr(follow, "TOGETHER", 0.1)
    tapped: list[float] = []
    saved: list[float] = []
    running: list[asyncio.Task[None]] = []

    async def watch(bus: Bus) -> None:
        with bus.subscribe(AnswerFinal, RecordSaved) as messages:
            async for message in messages:
                if isinstance(message, RecordSaved):
                    saved.append(time.monotonic())
                elif message.answer == "final":
                    tapped.append(time.monotonic())

    def bus_with_this_part() -> Bus:
        bus = Bus()
        running.extend(asyncio.create_task(one) for one in (watch(bus), part.run(bus)))
        return bus

    monkeypatch.setattr(player, "Bus", bus_with_this_part)
    expected = dialogue("corrected")
    store = Store()
    with store.in_one_piece():
        store.save(State(), State(meeting=_meeting(expected)))
    settings = load("claude", ClaudeSettings).model_copy(update={"offline": True})
    async with Claude(settings, replies=replies_to("corrected")) as claude:
        played = await _play(claude, "corrected", expected, store)
    store.close()

    await until(lambda: len(project.files()) > 1)
    first = time.monotonic()
    await until(lambda: len(project.files()) == 1 + len(played.records))
    for task in running:
        task.cancel()
    await asyncio.gather(*running, return_exceptions=True)
    print(f"\nrecord {saved[0] - tapped[0]:.2f} s after the tap, file {first - saved[0]:.2f} s after the record")
    assert first - saved[0] < TOGETHER + 3

    for name, record in played.records.items():
        text = project.text(f".buildberry/decisions/{name}.json")
        assert SharedDecision.model_validate_json(text) == record.shared, "what's written well is saved as it is"
        assert record.private.moment is not None
        assert record.private.moment.words not in text
        assert not any(person in text for person in expected.people)
        assert not any(line.text in text for line in lines_of("corrected"))
