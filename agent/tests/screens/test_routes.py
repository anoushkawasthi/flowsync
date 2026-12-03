"""Who may send a picture of the screen, what's refused, how pages get the saved ones, and their deleting."""

import asyncio
from collections.abc import Iterator
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from buildberry.bus import Bus
from buildberry.contracts.events import Screen, ServiceHealth
from buildberry.discover import Part
from buildberry.hub.engine import HubSettings
from buildberry.hub.server import make_app
from buildberry.places import data_folder
from buildberry.screens import part
from buildberry.screens.messages import ScreenArrived, SharingEnded, SharingGoesOn
from buildberry.screens.saved import save_list, save_picture, screens_of

from .conftest import picture

HOME = "http://127.0.0.1:8790"
SETTINGS = HubSettings(port=8790, pages="", last_words_seconds=0.05, busy_load=1000, busy_memory_mb=0)
KEY = "made-up-room-password"
FROM_ROOM = {"x-room-key": KEY, "content-type": "image/jpeg"}


async def room(bus: Bus) -> None:
    """Stands in for the meeting room, so a Google Meet meeting can start."""
    bus.publish(ServiceHealth(name="room", label="Room", state="ok", note=""))
    await asyncio.Event().wait()


class Heard:
    """What the routes handed this part."""

    def __init__(self) -> None:
        self.messages: list[object] = []

    async def run(self, bus: Bus) -> None:
        with bus.subscribe(ScreenArrived, SharingGoesOn, SharingEnded) as messages:
            async for message in messages:
                self.messages.append(message)


@pytest.fixture
def heard() -> Heard:
    return Heard()


@pytest.fixture
def client(data: Path, tmp_path: Path, heard: Heard) -> Iterator[TestClient]:
    (data_folder("room") / "password").write_text(KEY + "\n")
    parts = [Part("room", room, ("meet", "table")), Part("screens", part.run, part.FEATURES), Part("x", heard.run, ())]
    with TestClient(make_app(SETTINGS, parts, site=tmp_path / "site", data=data), base_url=HOME) as client:
        yield client


def start(client: TestClient, mode: str = "meet") -> str:
    with client.websocket_connect("/api/live", headers={"host": "127.0.0.1:8790"}) as page:
        hello = page.receive_json()
        assert "screens" in hello["features"]
        page.receive_json()
        page.send_json({"type": "start_meeting", "request": "start", "mode": mode, "title": "Checkout",
                        "everyone_agreed": True})  # fmt: skip
        while (event := page.receive_json())["type"] != "snapshot" or event["meeting"] is None:
            pass
        return str(event["meeting"]["id"])


def end(client: TestClient) -> None:
    with client.websocket_connect("/api/live", headers={"host": "127.0.0.1:8790"}) as page:
        page.receive_json()
        page.receive_json()
        page.send_json({"type": "end_meeting", "request": "end"})
        while client.get("/api/meetings").json()[0]["length"] is None:
            pass


def test_the_room_sends_a_picture_while_a_meet_call_is_on(client: TestClient, heard: Heard) -> None:
    meeting = start(client)
    assert client.post("/api/screens", content=picture(), headers=FROM_ROOM).status_code == 204
    webp = picture("libwebp", 320, 180)
    assert (
        client.post("/api/screens", content=webp, headers=FROM_ROOM | {"content-type": "image/webp"}).status_code == 204
    )
    assert client.post("/api/screens/still", headers=FROM_ROOM).status_code == 204
    assert client.post("/api/screens/stopped", headers=FROM_ROOM).status_code == 204
    arrived = [one for one in heard.messages if isinstance(one, ScreenArrived)]
    assert [(one.meeting, one.kind, one.width, one.height) for one in arrived] == [
        (meeting, "jpeg", 160, 90),
        (meeting, "webp", 320, 180),
    ]
    assert [type(one) for one in heard.messages[2:]] == [SharingGoesOn, SharingEnded]


@pytest.mark.parametrize(
    "headers",
    [
        {},  # no key
        {"x-room-key": "wrong"},
        {"x-room-key": KEY, "origin": HOME},  # a browser, even one of our own pages
        {"x-room-key": KEY, "origin": "https://evil.example"},
    ],
)
def test_only_the_room_may_send(client: TestClient, heard: Heard, headers: dict[str, str]) -> None:
    start(client)
    for path in ("/api/screens", "/api/screens/still", "/api/screens/stopped"):
        assert client.post(path, content=picture(), headers=headers).status_code == 403
    assert heard.messages == []


def test_nothing_without_a_room(client: TestClient, data: Path, heard: Heard) -> None:
    start(client)
    (data / "room" / "password").unlink()
    assert client.post("/api/screens", content=picture(), headers=FROM_ROOM).status_code == 403
    assert heard.messages == []


@pytest.mark.parametrize(
    ("content", "status"),
    [
        (b"", 415),
        (b"<svg xmlns='http://www.w3.org/2000/svg'/>", 415),
        (b"GIF89a" + bytes(100), 415),
        (picture()[:-200], 415),  # cut off
        (picture(width=1920, height=1080), 422),  # wider than the add-on sends
        (picture(width=8, height=8), 422),
        (picture() + bytes(2_000_001), 413),
    ],
)
def test_wrong_and_too_big_pictures_are_refused(client: TestClient, heard: Heard, content: bytes, status: int) -> None:
    start(client)
    assert client.post("/api/screens", content=content, headers=FROM_ROOM).status_code == status
    assert heard.messages == []


def test_only_while_a_google_meet_meeting_is_on(client: TestClient, heard: Heard) -> None:
    assert client.post("/api/screens", content=picture(), headers=FROM_ROOM).status_code == 409
    start(client, "table")
    assert client.post("/api/screens", content=picture(), headers=FROM_ROOM).status_code == 409
    assert client.post("/api/screens/still", headers=FROM_ROOM).status_code == 204  # and nothing comes of it
    assert heard.messages == []


def test_pages_get_a_meetings_pictures_and_deleting_its_voices_deletes_them(client: TestClient) -> None:
    meeting = start(client)
    screen = Screen(id="screen-made-up", at=12_000, width=160, height=90, cards=("card-1",))
    save_picture(screen.id, "jpeg", picture())
    save_list(meeting, [screen])

    assert client.get(f"/api/meetings/{meeting}/screens").json() == [screen.model_dump(mode="json")]
    shown = client.get(f"/api/screens/{screen.id}")
    assert shown.status_code == 200
    assert shown.content == picture()
    assert shown.headers["content-type"] == "image/jpeg"
    assert shown.headers["cache-control"] == "no-store"
    assert client.get("/api/meetings/meeting-nothing/screens").status_code == 404
    assert client.get("/api/screens/screen-nothing").status_code == 404
    assert client.get("/api/screens/..%2Fpassword").status_code in (404, 422)

    end(client)
    with client.websocket_connect("/api/live", headers={"host": "127.0.0.1:8790"}) as page:
        page.receive_json()
        page.receive_json()
        assert client.delete(f"/api/meetings/{meeting}/voices").status_code == 204
        while (event := page.receive_json())["type"] != "screen":
            pass
        assert event["screen"] == screen.model_dump(mode="json") | {"cards": []}  # an open page takes it away
    assert screens_of(meeting) == []
    assert client.get(f"/api/meetings/{meeting}/screens").json() == []
    assert client.get(f"/api/screens/{screen.id}").status_code == 404
    assert not any((data_folder("screens")).iterdir())


def test_a_broken_list_never_stops_the_deleting(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    meeting = start(client)
    (data_folder("screens") / f"{meeting}.json").write_text("{ not a list")
    assert client.get(f"/api/meetings/{meeting}/screens").json() == []

    end(client)
    assert client.delete(f"/api/meetings/{meeting}/voices").status_code == 204  # so the pages were told too
    assert not (data_folder("screens") / f"{meeting}.json").exists()
    assert "can't be read, so it counts as empty" in caplog.text
