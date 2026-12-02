"""The real program in its own process, with real connections: killed, asked by several pages, and closed to others."""

import asyncio
import json
import os
import random
import signal
import socket
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, InvalidStatus

if TYPE_CHECKING:
    from .conftest import Follower

START = {"type": "start_meeting", "mode": "table", "title": "Orders", "everyone_agreed": True}


class Program:
    def __init__(self, data: Path) -> None:
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            self.port: int = free.getsockname()[1]
        self._environment = {**os.environ, "BUILDBERRY_DATA": str(data), "BUILDBERRY_HUB_PORT": str(self.port)}
        self._process: subprocess.Popen[bytes] | None = None

    def start(self, *command: str) -> None:
        command = command or (str(Path(__file__).with_name("program.py")),)
        self._process = subprocess.Popen([sys.executable, *command], env=self._environment)

    def stop(self, how: signal.Signals = signal.SIGKILL) -> None:
        if self._process is not None:
            self._process.send_signal(how)
            self._process.wait(timeout=20)

    async def open(self, origin: str | None = None) -> ClientConnection:
        """Connect as soon as it answers."""
        async with asyncio.timeout(60):
            while True:
                try:
                    return await connect(f"ws://127.0.0.1:{self.port}/api/live", origin=origin, max_size=None)  # type: ignore[arg-type]
                except OSError:
                    await asyncio.sleep(0.05)


@pytest.fixture
def program(tmp_path: Path) -> Iterator[Program]:
    program = Program(tmp_path)
    yield program
    program.stop()


async def follow(page: "Follower", connection: ClientConnection, until: Any) -> None:
    async with asyncio.timeout(60):
        while not (page.shown and until(page)):
            page.follow(str(await connection.recv()))


def add(number: int) -> dict[str, Any]:
    card = {"op": "add", "card": f"card-{number}", "kind": "idea", "text": f"Idea {number}"}
    return {"type": "step_request", "request": f"add-{number}", "actions": [card]}


async def test_a_kill_in_the_middle_of_a_meeting_loses_no_step(
    program: Program, new_follower: "type[Follower]"
) -> None:
    sent = 0
    seen: dict[str, Any] = {}

    async def join() -> "tuple[Follower, ClientConnection]":
        """Connect as a page does after it lost the program: check what's there, and send everything again."""
        page, connection = new_follower(), await program.open()
        await follow(page, connection, lambda _: True)
        assert seen.items() <= page.shown["cards"].items(), "what a page has seen is still there"
        await connection.send(json.dumps({**START, "request": "start"}))
        for number in range(sent):
            await connection.send(json.dumps(add(number)))
        await follow(page, connection, lambda page: page.shown["meeting"] and len(page.shown["cards"]) == sent)
        assert page.shown["last_step"] == sent, "each was carried out once, however often it was sent"
        assert "refused" not in page.types()
        return page, connection

    async def keep_adding(connection: ClientConnection) -> None:
        nonlocal sent
        while True:
            sent += 1
            await connection.send(json.dumps(add(sent - 1)))
            await asyncio.sleep(0.002)

    for _ in range(3):
        program.start()
        page, connection = await join()
        enough = sent + 40
        adding = asyncio.create_task(keep_adding(connection))
        await follow(page, connection, lambda page, enough=enough: len(page.shown["cards"]) >= enough)
        program.stop(signal.SIGKILL)
        with pytest.raises(ConnectionClosed):
            while True:
                page.follow(str(await connection.recv()))
        adding.cancel()
        await asyncio.gather(adding, return_exceptions=True)
        seen = page.shown["cards"]

    program.start()
    _, connection = await join()
    await connection.close()


def any_action(chance: random.Random) -> dict[str, Any]:
    card, other = chance.sample([f"card-{number}" for number in range(8)], 2)
    link = f"link-{chance.randrange(20)}"
    return chance.choice(
        [
            {"op": "add", "card": card, "kind": chance.choice(["idea", "question", "job"]), "text": card},
            {"op": "change", "card": card, "changes": {"text": f"Text {chance.random()}"}},
            {"op": "change", "card": card, "changes": {"parent": other}},
            {"op": "change", "card": card, "changes": {"place": {"x": chance.random(), "y": 0}}},
            {"op": "link", "link": link, "kind": "supports", "source": card, "target": other},
            {"op": "withdraw", "target": card, "why": "No"},
            {"op": "undo", "step": chance.randrange(1, 60)},
        ]
    )


async def test_pages_that_all_change_the_board_end_up_with_the_same_one(
    program: Program, new_follower: "type[Follower]"
) -> None:
    program.start()
    watching, watching_connection = new_follower(), await program.open()
    await watching_connection.send(json.dumps({**START, "request": "start"}))
    await follow(watching, watching_connection, lambda page: page.shown["meeting"] is not None)

    async def use(number: int) -> "tuple[Follower, ClientConnection]":
        """Change things at random, and lose the connection now and then."""
        chance = random.Random(number)
        for visit in range(4):
            page, connection = new_follower(), await program.open()
            await follow(page, connection, lambda _: True)
            for turn in range(60):
                actions = [any_action(chance) for _ in range(chance.choice([1, 1, 2]))]
                request = {"type": "step_request", "request": f"{number}-{visit}-{turn}", "actions": actions}
                await connection.send(json.dumps(request))
                if chance.random() < 0.3:
                    page.follow(str(await connection.recv()))
            if visit < 3:
                connection.transport.abort()
        return page, connection

    users = await asyncio.gather(*(use(number) for number in range(4)))
    last = {f"card-{100 + number}" for number in range(len(users))}
    for number, (_, connection) in enumerate(users):
        await connection.send(json.dumps(add(100 + number)))  # each page's last, so nothing comes after all four
    everybody = [(watching, watching_connection), *users]
    for page, connection in everybody:
        await follow(page, connection, lambda page: last <= page.shown["cards"].keys())
        await connection.close()

    newcomer, connection = new_follower(), await program.open()
    await follow(newcomer, connection, lambda _: True)
    await connection.close()
    assert newcomer.shown["last_step"] > 20
    for page, _ in everybody:
        assert page.shown == newcomer.shown


async def test_another_website_cannot_connect(program: Program) -> None:
    program.start()
    own = await program.open(origin=f"http://localhost:{program.port}")
    await own.close()
    for origin in ("https://evil.example", "http://localhost:3000", "null"):
        with pytest.raises(InvalidStatus) as refused:
            await program.open(origin=origin)
        assert refused.value.response.status_code == 403


async def test_it_listens_only_on_this_machine(program: Program) -> None:
    program.start()
    await (await program.open()).close()
    with socket.socket() as other, pytest.raises(OSError):
        other.settimeout(5)
        other.connect(("127.0.0.2", program.port))  # this machine too, but not the address it listens at


async def test_the_commands(program: Program, tmp_path: Path, new_follower: "type[Follower]") -> None:
    program.start("-m", "buildberry.cli", "start")
    await (await program.open()).close()
    program.stop(signal.SIGTERM)
    assert (tmp_path / "hub" / "hub.sqlite3").exists()
    before = sorted((tmp_path / "hub").iterdir())

    program.start("-m", "buildberry.cli", "play-sample", "--speed", "200")
    page, connection = new_follower(), await program.open()
    await follow(page, connection, lambda page: page.shown["meeting"] and page.shown["meeting"]["length"])
    await connection.close()
    assert page.shown["last_step"] == 27
    program.stop(signal.SIGTERM)
    assert sorted((tmp_path / "hub").iterdir()) == before, "the sample isn't kept with real meetings"
