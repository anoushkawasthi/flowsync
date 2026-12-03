"""Bringing the agent into a Google Meet call, in the whole program with a made-up meeting room."""

import time
from collections.abc import Callable, Iterator
from typing import Any

import httpx2
import pytest
from starlette.testclient import TestClient

from buildberry.discover import Part
from buildberry.hub.engine import HubSettings
from buildberry.hub.server import make_app
from buildberry.sound import call, part, ready
from buildberry.sound.ready import SoundSettings
from buildberry.sound.room import BridgeStatus, CallStatus, RoomStatus

SETTINGS = HubSettings(port=8790, pages="", last_words_seconds=0, busy_load=1000, busy_memory_mb=0)
HERE = "https://meet.google.com/abc-defg-hij"
ELSEWHERE = "https://meet.google.com/klm-nopq-rst"
BRIDGE = BridgeStatus(program=True, meeting=False, sound=False, problem="")


class Room:
    """What the meeting room says. None is a room that isn't running."""

    def __init__(self) -> None:
        self.status: RoomStatus | None = RoomStatus(
            chrome=True, screen=True, bridge=BRIDGE, speaker=False, microphone=False, quiet_seconds=0
        )

    async def ask(self, settings: SoundSettings, client: httpx2.AsyncClient) -> RoomStatus | None:
        return self.status

    def says(self, **values: Any) -> None:
        assert self.status
        self.status = self.status.model_copy(update={"call": CallStatus(**values)})


@pytest.fixture
def room(monkeypatch: pytest.MonkeyPatch) -> Room:
    room = Room()
    monkeypatch.setattr(call, "ask_room", room.ask)
    monkeypatch.setattr(ready, "ask_room", room.ask)
    for name in ("LOOK_SECONDS", "GONE_SECONDS", "SILENT_SECONDS", "OPENING_SECONDS", "START_SECONDS"):
        monkeypatch.setattr(call, name, getattr(call, name) / 50)
    return room


def program() -> TestClient:
    app = make_app(SETTINGS, [Part("sound", part.run, part.FEATURES)])
    return TestClient(app, base_url="http://127.0.0.1:8790")


@pytest.fixture
def client(room: Room) -> Iterator[TestClient]:
    with program() as client:
        yield client


def bring(client: TestClient, where: str = HERE, request: str = "one") -> Any:
    wish = {"request": request, "call": where, "title": "Orders", "people": ["Asha"], "everyone_agreed": True}
    return client.post("/api/call", json=wish)


def until(client: TestClient, right: Callable[[Any], bool]) -> Any:
    for _ in range(500):
        state = client.get("/api/call").json()
        if right(state):
            return state
        time.sleep(0.01)
    raise AssertionError(state)


def way(name: str) -> Callable[[Any], bool]:
    return lambda state: bool(state["way"] and state["way"]["state"] == name)


def meetings(client: TestClient) -> Any:
    return client.get("/api/meetings").json()


def come_in(client: TestClient, room: Room) -> Any:
    assert bring(client).status_code == 200
    room.says(request="one", state="in_call", joined=HERE)
    return until(client, lambda state: state["on"])


def test_from_the_press_to_the_meeting(client: TestClient, room: Room) -> None:
    assert client.get("/api/call").json() == {"way": None, "on": None}
    started = bring(client).json()["way"]
    assert (started["call"], started["state"], started["problem"]) == (HERE, "opening", None)

    room.says(request="one", state="asking")
    until(client, way("asking"))
    assert meetings(client) == [], "the meeting waits for the agent"

    room.says(request="one", state="in_call", joined=HERE)
    state = until(client, lambda state: state["on"])
    assert state["way"] is None
    (meeting,) = meetings(client)
    assert state["on"] == {"meeting": meeting["id"], "call": HERE}
    assert (meeting["mode"], meeting["title"], meeting["people"]) == ("meet", "Orders", ["Asha"])


@pytest.mark.parametrize("problem", ["signed_out", "refused", "not_let_in", "wrong_link"])
def test_what_the_browser_says_went_wrong(client: TestClient, room: Room, problem: str) -> None:
    bring(client)
    room.says(request="one", state=problem)
    gone = until(client, way("problem"))["way"]
    assert gone["problem"] == problem
    assert gone["said"]
    assert gone["do"]
    assert meetings(client) == []

    room.says(request="one", state="in_call", joined=HERE)
    time.sleep(0.1)
    assert meetings(client) == [], "a wish that's over stays over"
    assert bring(client, request="two").json()["way"]["state"] == "opening"


def test_without_a_room(client: TestClient, room: Room) -> None:
    there, room.status = room.status, None
    bring(client)
    gone = until(client, way("problem"))["way"]
    assert gone["problem"] == "no_room"
    assert "room start" in gone["do"]

    assert there
    room.status = there.model_copy(update={"chrome": False})
    bring(client, request="two")
    assert until(client, way("problem"))["way"]["problem"] == "no_browser"


def test_a_room_that_says_nothing_about_the_call(client: TestClient, room: Room) -> None:
    """As one does whose add-on is older than this, or that still talks about an earlier wish."""
    room.says(request="earlier", state="in_call", joined=HERE)
    bring(client)
    assert until(client, way("problem"))["way"]["problem"] == "no_browser"
    assert meetings(client) == []


def test_a_page_of_meet_that_the_browser_does_not_know(client: TestClient, room: Room) -> None:
    bring(client)
    room.says(request="one", state="opening")
    assert until(client, way("problem"))["way"]["problem"] == "no_way_in"


def test_waiting_to_be_let_in_takes_as_long_as_it_takes(client: TestClient, room: Room) -> None:
    bring(client)
    room.says(request="one", state="asking")
    time.sleep(1.5)
    assert client.get("/api/call").json()["way"]["state"] == "asking"


def test_stopping_it_on_the_way(client: TestClient, room: Room) -> None:
    bring(client)
    assert client.delete("/api/call/another").json()["way"], "only the page that knows it stops it"
    assert client.delete("/api/call/one").json()["way"] is None
    room.says(request="one", state="in_call", joined=HERE)
    time.sleep(0.1)
    assert meetings(client) == []


def test_only_one_call_and_one_meeting(client: TestClient, room: Room) -> None:
    bring(client)
    assert bring(client, request="two").json()["way"]["request"] == "one", "a second press changes nothing"
    refused = bring(client, ELSEWHERE, "three")
    assert (refused.status_code, "another call" in refused.json()["detail"]) == (409, True)

    room.says(request="one", state="in_call", joined=HERE)
    until(client, lambda state: state["on"])
    assert bring(client, request="four").json()["on"]["call"] == HERE
    refused = bring(client, ELSEWHERE, "five")
    assert (refused.status_code, "Another meeting" in refused.json()["detail"]) == (409, True)
    assert len(meetings(client)) == 1


@pytest.mark.parametrize(
    "link",
    [
        "http://meet.google.com/abc-defg-hij",
        "https://meet.google.com/abc-defg-hij?authuser=1",
        "https://meet.google.com/abc-defg-hij/",
        "https://meet.google.com/abc-defg-hij\n",
        "https://meet.google.com/ABC-defg-hij",
        "https://meet.google.com/landing",
        "https://meet.google.com.example.com/abc-defg-hij",
        "https://example.com/https://meet.google.com/abc-defg-hij",
        "javascript:alert(1)",
        "",
    ],
)
def test_nothing_but_a_calls_link_is_taken(client: TestClient, link: str) -> None:
    assert bring(client, link).status_code == 422
    assert client.get("/api/call").json()["way"] is None


def test_everyone_has_to_agree(client: TestClient) -> None:
    wish = {"request": "one", "call": HERE, "title": "Orders", "everyone_agreed": False}
    assert client.post("/api/call", json=wish).status_code == 422


def test_another_meeting_begins_on_the_way(client: TestClient) -> None:
    bring(client)
    start = {"type": "start_meeting", "request": "table", "mode": "table", "title": "Table", "everyone_agreed": True}
    with client.websocket_connect("/api/live", headers={"host": "127.0.0.1:8790"}) as socket:
        socket.send_json(start)
        state = until(client, way("problem"))
    assert (state["way"]["problem"], state["on"]) == ("other_meeting", None)


def test_the_call_is_known_after_a_restart_and_gone_after_the_end(room: Room) -> None:
    with program() as client:
        before = come_in(client, room)
    with program() as client:
        assert until(client, lambda state: state["on"]) == before
        with client.websocket_connect("/api/live", headers={"host": "127.0.0.1:8790"}) as socket:
            socket.send_json({"type": "end_meeting", "request": "end"})
            until(client, lambda state: not state["on"])
    with program() as client:
        assert client.get("/api/call").json() == {"way": None, "on": None}


def test_a_call_that_somebody_joined_by_hand(client: TestClient, room: Room) -> None:
    room.says(joined=ELSEWHERE)
    start = {"type": "start_meeting", "mode": "meet", "title": "By hand", "everyone_agreed": True}
    with client.websocket_connect("/api/live", headers={"host": "127.0.0.1:8790"}) as socket:
        for number in range(100):  # refused until the program has seen the room
            socket.send_json(start | {"request": f"hand-{number}"})
            if meetings(client):
                break
            time.sleep(0.02)
        assert until(client, lambda state: state["on"])["on"]["call"] == ELSEWHERE
