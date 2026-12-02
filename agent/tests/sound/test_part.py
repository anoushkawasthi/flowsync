"""A recording that's started from a page, in the whole program."""

import math
import time
from collections.abc import Iterator
from functools import partial
from pathlib import Path
from shutil import copy
from typing import Any

import pytest
from starlette.testclient import TestClient

from buildberry.discover import Part, parts
from buildberry.hearing.dialogue import lines_of, sound_of
from buildberry.hub.engine import HubSettings
from buildberry.hub.server import make_app
from buildberry.sound import part
from buildberry.sound.saver import cut, sound_file

SETTINGS = HubSettings(port=8790, pages="", last_words_seconds=1, busy_load=1000, busy_memory_mb=0)


def program(speed: float = math.inf) -> TestClient:
    app = make_app(SETTINGS, [Part("sound", partial(part.run, speed=speed), part.FEATURES)])
    return TestClient(app, base_url="http://127.0.0.1:8790")


@pytest.fixture
def client() -> Iterator[TestClient]:
    with program() as client:
        yield client


def start(socket: Any, recording: str) -> None:
    request = {"type": "start_meeting", "request": recording, "mode": "recording", "title": "Played"}
    socket.send_json(request | {"recording": recording})


def until_it_ends(client: TestClient) -> dict[str, Any]:
    for _ in range(600):
        meetings = client.get("/api/meetings").json()
        if meetings and meetings[0]["length"] is not None:
            found: dict[str, Any] = client.get(f"/api/meetings/{meetings[0]['id']}").json()
            return found
        time.sleep(0.05)
    raise AssertionError("the meeting didn't end")


def test_the_part_is_found() -> None:
    assert "recordings" in next(found for found in parts() if found.name == "sound").features


def test_the_test_dialogue_comes_first_then_the_private_recordings(client: TestClient, data: Path) -> None:
    dialogues = client.get("/api/recordings").json()
    assert [part.recordings()[name] for name in dialogues] == [sound_of("corrected"), sound_of("not_corrected")]
    (data / "recordings" / "b.m4a").write_bytes(b"")
    (data / "recordings" / "a.wav").write_bytes(b"")
    (data / "recordings" / ".hidden").write_bytes(b"")
    assert client.get("/api/recordings").json() == [*dialogues, "a.wav", "b.m4a"]


def test_a_page_plays_the_dialogue(client: TestClient) -> None:
    name = client.get("/api/recordings").json()[1]
    with client.websocket_connect("ws://127.0.0.1:8790/api/live") as socket:
        start(socket, name)
        saved = until_it_ends(client)
    assert saved["lines"] == [line.model_dump(mode="json") for line in lines_of("not_corrected")]
    assert [speaker["id"] for speaker in saved["speakers"]] == ["speaker-1", "speaker-2"]
    assert saved["gaps"] == []
    assert any(cut(saved["meeting"]["id"], 1000, 2000))


def test_another_recording_is_played_and_saved(client: TestClient, data: Path) -> None:
    part.recordings()
    copy(sound_of("corrected"), data / "recordings" / "ours.ogg")
    with client.websocket_connect("ws://127.0.0.1:8790/api/live") as socket:
        start(socket, "ours.ogg")
        saved = until_it_ends(client)
    assert saved["lines"] == []
    assert sound_file(saved["meeting"]["id"]).stat().st_size > 160 * 32_000


@pytest.mark.parametrize("name", ["nothing.wav", "../../secret.wav", "notes.txt"])
def test_what_cannot_be_played_ends_the_meeting(client: TestClient, data: Path, name: str) -> None:
    part.recordings()
    (data / "recordings" / "notes.txt").write_text("not sound")
    (data / "secret.wav").write_bytes(b"")
    with client.websocket_connect("ws://127.0.0.1:8790/api/live") as socket:
        start(socket, name)
        assert until_it_ends(client)["lines"] == []


def test_a_recording_that_was_stopped_in_the_middle_ends_when_the_program_starts_again() -> None:
    with program(speed=20) as client, client.websocket_connect("ws://127.0.0.1:8790/api/live") as socket:
        start(socket, client.get("/api/recordings").json()[0])
        while socket.receive_json()["type"] != "heard":
            pass
    with program() as client:
        assert until_it_ends(client)["lines"]
