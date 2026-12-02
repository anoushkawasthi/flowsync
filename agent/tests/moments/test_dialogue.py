"""Both versions of the test dialogue, from the talk to the clips that a page plays."""

import io
import math
import wave
from typing import TYPE_CHECKING

import pytest
from starlette.testclient import TestClient

from buildberry.claude import Claude, find_quote
from buildberry.claude.options import ClaudeSettings
from buildberry.discover import Part
from buildberry.hearing.dialogue import VERSIONS, dialogue, lines_of, sound_of
from buildberry.hub.engine import HubSettings
from buildberry.hub.server import make_app
from buildberry.hub.state import State
from buildberry.hub.store import Store
from buildberry.moments import part
from buildberry.notes.dialogue import _meeting, _play, replies_to
from buildberry.settings import load
from buildberry.sound.recording import Recording
from buildberry.sound.saver import Saver, cut

if TYPE_CHECKING:
    from buildberry.hearing.dialogue import Version

# The line that settled each decision, where it isn't the one with the deciding words.
AGREED = {"decision-api-rate-limiting-in-middleware": "line-18", "decision-api-rate-limiting": "line-18"}


@pytest.mark.parametrize("version", VERSIONS)
async def test_every_clip_has_its_decisions_words(version: "Version") -> None:
    expected = dialogue(version)
    meeting = _meeting(expected)
    store = Store()
    with store.in_one_piece():
        store.save(State(), State(meeting=meeting))
    settings = load("claude", ClaudeSettings).model_copy(update={"offline": True})
    async with Claude(settings, replies=replies_to(version)) as claude:
        played = await _play(claude, version, expected, store)
    store.close()
    with Saver(meeting.id) as saver:
        async for piece in Recording(sound_of(version), math.inf).pieces():
            saver.save(piece)

    hub = HubSettings(port=8790, pages="", last_words_seconds=1, busy_load=1000, busy_memory_mb=0)
    app = make_app(hub, [Part("moments", part.run, part.FEATURES)])
    lines = {line.id: line for line in lines_of(version)}
    with TestClient(app, base_url="http://127.0.0.1:8790") as client:
        records = {record["shared"]["id"]: record for record in client.get("/api/decisions").json()}
        assert records.keys() == played.records.keys()
        for name, record in records.items():
            moment = record["private"]["moment"]
            with wave.open(io.BytesIO(client.get(f"/api/clips/{moment['clip']}").content)) as file:
                assert 10 <= file.getnframes() / file.getframerate() <= 40
                clip = file.readframes(file.getnframes())
            (line,) = [one for one in lines.values() if one.start == moment["start"]]
            assert find_quote(moment["words"], line.text)
            agreed = lines[AGREED.get(name, line.id)]
            # Exactly this line's sound is in it, with a little on both sides, and the line that settled it.
            place = clip.index(cut(meeting.id, line.start, line.end))
            assert place > 0
            assert clip.index(cut(meeting.id, agreed.start, agreed.end)) >= place
            assert not clip.endswith(cut(meeting.id, agreed.start, agreed.end))
            assert "clip" not in str(record["shared"])
