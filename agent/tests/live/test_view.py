"""The door of the meeting room's private view. Behind it is a browser that's signed in to Google."""

import asyncio
import importlib.util
from collections.abc import AsyncIterator
from pathlib import Path
from types import ModuleType

import pytest
from aiohttp.test_utils import TestClient, TestServer

from buildberry.places import REPO
from buildberry.sound.room import CallStatus, write

VIEW = REPO / "deploy" / "meet" / "room" / "view.py"
PASSWORD = "made-up-for-this-test"

type Client = TestClient  # type: ignore[type-arg]


@pytest.fixture
def view(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    (tmp_path / "password").write_text(f"{PASSWORD}\n")
    monkeypatch.setenv("ROOM_PASSWORD_FILE", str(tmp_path / "password"))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    spec = importlib.util.spec_from_file_location("room_view", VIEW)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
async def client(view: ModuleType, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Client]:
    real, view.slept = asyncio.sleep, []  # type: ignore[attr-defined]

    async def sleep(seconds: float) -> None:
        view.slept.append(seconds)
        await real(0)

    monkeypatch.setattr(view.asyncio, "sleep", sleep)
    async with TestClient(TestServer(view.app)) as client:
        yield client


@pytest.mark.parametrize("path", ["/screen", "/events", "/signed-in"])
async def test_nothing_is_shown_without_the_password(client: Client, path: str) -> None:
    assert (await client.get(path)).status == 401
    client.session.cookie_jar.update_cookies({"meeting_room": "guessed"}, client.make_url("/"))
    assert (await client.get(path)).status == 401


async def test_the_password_opens_it_and_isnt_in_the_cookie(client: Client) -> None:
    assert PASSWORD not in await (await client.get("/")).text()
    answer = await client.post("/login", data=PASSWORD, headers={"X-Forwarded-Proto": "https"})
    cookie = answer.headers["Set-Cookie"]
    assert PASSWORD not in cookie
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie and "Secure" in cookie
    assert (await client.post("/login", data=PASSWORD)).status == 200
    assert (await client.get("/signed-in")).status == 200


async def test_wrong_tries_wait_longer_and_longer(view: ModuleType, client: Client) -> None:
    for _ in range(7):
        assert (await client.post("/login", data="wrong")).status == 401
    assert view.slept == [1, 2, 4, 8, 16, 30, 30]
    assert (await client.post("/login", data=PASSWORD)).status == 200
    await client.post("/login", data="wrong")
    assert view.slept[-1] == 1


async def test_only_a_few_tries_can_wait(view: ModuleType, client: Client) -> None:
    async with view.door._one_at_a_time:
        waiting = [asyncio.create_task(view.door.opens("wrong")) for _ in range(view.MOST_WAITING)]
        for _ in range(5):
            await asyncio.get_running_loop().run_in_executor(None, int)
        assert (await client.post("/login", data=PASSWORD)).status == 429
    assert await asyncio.gather(*waiting) == [False] * view.MOST_WAITING


async def test_another_website_cant_ask_for_anything(client: Client) -> None:
    assert (await client.post("/login", data=PASSWORD, headers={"Origin": "https://example.com"})).status == 403


async def test_its_health_is_for_the_program_too(client: Client) -> None:
    answer = await client.get("/health")
    assert answer.status == 503
    assert (await answer.json())["chrome"] is False


async def test_it_says_at_once_how_far_the_browser_is_on_its_way(view: ModuleType, client: Client) -> None:
    assert (await (await client.get("/health")).json())["call"] is None
    for state in ("opening", "asking", "refused"):
        now = CallStatus(joined=None, request="one", state=state)
        write(view.CALL, now)
        assert (await (await client.get("/health")).json())["call"] == now.model_dump()
