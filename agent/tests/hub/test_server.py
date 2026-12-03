"""Who may connect, what's at which address, and the site's files."""

import asyncio
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from buildberry.bus import Bus
from buildberry.contracts.events import EndMeeting
from buildberry.contracts.inside import MeetingStarted
from buildberry.discover import Part
from buildberry.hub import sample, server
from buildberry.hub.engine import HubSettings
from buildberry.hub.server import make_app
from buildberry.settings import SettingsError, load

if TYPE_CHECKING:
    from .conftest import Follower

HOME = "http://127.0.0.1:8790"
FRONT = "https://hub.example.ts.net"
SETTINGS = HubSettings(port=8790, pages=FRONT, last_words_seconds=1, busy_load=1000, busy_memory_mb=0)


async def broken(bus: Bus) -> None:
    raise RuntimeError("broken on purpose")


async def play(bus: Bus) -> None:
    await sample.play(bus, speed=1_000_000)


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    parts = [Part("sample", play, sample.FEATURES), Part("broken", broken, ())]
    app = make_app(SETTINGS, parts, site=tmp_path / "site", data=tmp_path)

    @app.post("/api/change")
    async def change() -> str:
        return "changed"

    app.router.routes.insert(0, app.router.routes.pop())
    with TestClient(app, base_url=HOME) as client:
        yield client


def connects(client: TestClient, headers: dict[str, str]) -> bool:
    try:
        with client.websocket_connect("/api/live", headers=headers) as socket:
            return bool(socket.receive_json()["type"] == "hello")
    except WebSocketDisconnect:
        return False


def test_only_our_pages_and_an_extensions_put_a_page_into_a_frame(client: TestClient) -> None:
    for address in ("/", "/board", "/api/meetings", "/no-such-page"):
        rule = client.get(address).headers["content-security-policy"]
        assert rule == "frame-ancestors 'self' chrome-extension:", address


@pytest.mark.parametrize(
    ("host", "origin", "allowed"),
    [
        ("127.0.0.1:8790", HOME, True),
        ("localhost:8790", "http://localhost:8790", True),
        ("hub.example.ts.net", FRONT, True),
        ("127.0.0.1:8790", None, True),  # not a browser
        ("127.0.0.1:8790", "https://evil.example", False),
        ("127.0.0.1:8790", "http://127.0.0.1:3000", False),  # another program's page on this machine
        ("127.0.0.1:8790", "http://hub.example.ts.net", False),
        ("127.0.0.1:8790", "https://hub.example.ts.net.evil.example", False),
        ("127.0.0.1:8790", "null", False),
        ("127.0.0.1:8790", "", False),
    ],
)
def test_only_our_pages_connect_and_change(client: TestClient, host: str, origin: str | None, allowed: bool) -> None:
    headers = {"host": host} | ({} if origin is None else {"origin": origin})
    assert connects(client, headers) is allowed
    assert client.post("/api/change", headers=headers).status_code == (200 if allowed else 403)


@pytest.mark.parametrize("host", ["evil.example:8790", "evil.example", "127.0.0.1", "127.0.0.1:80", ""])
def test_another_host_name_gets_nothing(client: TestClient, host: str) -> None:
    """A website can point its own name at this machine. Its pages then come from the same address as the program."""
    assert client.get("/api/meetings", headers={"host": host}).status_code == 403
    assert not connects(client, {"host": host, "origin": f"http://{host}"})


@pytest.mark.parametrize("wrong", ["hub.example.ts.net", "https://a.example/board", "https://a.example/", "*"])
def test_a_wrong_page_address_is_said(wrong: str) -> None:
    with pytest.raises(SettingsError, match="pages"):
        make_app(SETTINGS.model_copy(update={"pages": f"{FRONT} {wrong}"}))


def test_the_settings_file_is_right(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUILDBERRY_HUB_PAGES", f"{FRONT} https://other.example")
    pages = server.allowed_pages(load("hub", HubSettings))
    assert {FRONT, "https://other.example"} < pages


def test_the_sample_meeting_and_what_was_saved(client: TestClient, new_follower: "type[Follower]") -> None:
    """Also: a part that breaks is named, and the rest goes on."""
    page = new_follower()
    with client.websocket_connect("ws://127.0.0.1:8790/api/live") as socket:
        while not page.shown or page.shown["meeting"] is None or page.shown["meeting"]["length"] is None:
            page.follow(socket.receive_text())
    (meeting,) = client.get("/api/meetings").json()
    saved = client.get(f"/api/meetings/{meeting['id']}").json()
    assert meeting == page.shown["meeting"]
    again = new_follower()
    again.follow(client.get(f"/api/meetings/{meeting['id']}").text)
    assert again.shown == page.shown
    assert [service["name"] for service in saved["health"]["services"] if service["state"] == "down"] == ["broken"]

    sampled = {name: sample._read(f"{name}.json") for name in ("board", "steps", "talk", "decisions")}
    assert saved["board"] == sampled["board"]
    assert saved["lines"] == sampled["talk"]
    decisions = client.get("/api/decisions").json()
    assert sorted(decisions, key=str) == sorted(sampled["decisions"], key=str)
    assert client.get("/api/decisions/decision-rest-api").json() in decisions
    for nothing in ("/api/meetings/meeting-x", "/api/decisions/decision-x", "/api/x", "/api/live"):
        assert client.get(nothing).status_code == 404


def test_the_site(client: TestClient, tmp_path: Path) -> None:
    assert "isn't built" in client.get("/").text

    (tmp_path / "secret.txt").write_text("secret")
    site = tmp_path / "site"
    (site / "_next" / "static").mkdir(parents=True)
    (site / "decisions").mkdir()
    (site / "index.html").write_text("front")
    (site / "meetings.html").write_text("meetings")
    (site / "decisions" / "index.html").write_text("decisions")
    (site / "404.html").write_text("no such page")
    (site / "_next" / "static" / "a1b2.js").write_text("code")
    assert client.get("/").text == "front"
    assert client.get("/meetings").text == "meetings"
    assert client.get("/decisions/").text == "decisions"
    assert client.get("/meetings").headers["cache-control"] == "no-cache"
    assert "cache-control" not in client.get("/_next/static/a1b2.js").headers
    assert (client.get("/x").status_code, client.get("/x").text) == (404, "no such page")
    for outside in ("/../secret.txt", "/%2e%2e/secret.txt", "/..%2fsecret.txt", "/%2e%2e/secret"):
        assert "secret" not in client.get(outside).text


async def test_a_part_listens_before_the_engine_speaks(tmp_path: Path) -> None:
    heard: list[str] = []

    async def first(bus: Bus) -> None:
        for _, message in list(sample.messages())[:20]:
            bus.publish(message)

    async def second(bus: Bus) -> None:
        with bus.subscribe(MeetingStarted, EndMeeting) as messages:
            async for message in messages:
                heard.append(type(message).__name__)

    for part in (first, second):
        app = make_app(SETTINGS, [Part("part", part, ())], data=tmp_path)
        async with app.router.lifespan_context(app):
            await asyncio.sleep(0.05)
    assert heard == ["MeetingStarted"]
