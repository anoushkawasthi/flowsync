"""Joining a call and the agent's hand in the real meeting room, on a page like Google Meet's.

It's the room's own Chrome, with the add-on as the image brings it in. The name `meet.google.com` leads to the test's
page, so nothing is sent to Google. `BUILDBERRY_CALL=1` runs it, as it does `test_call.py`.
"""

import asyncio
import json
import os
import ssl
import subprocess
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, suppress
from http import HTTPStatus
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx2
import pytest
from websockets.asyncio.server import ServerConnection, serve
from websockets.datastructures import Headers
from websockets.http11 import Request, Response

from buildberry.bus import Bus
from buildberry.contracts.events import Hand, HandUp
from buildberry.contracts.inside import MeetingStarted, StepsProposed
from buildberry.contracts.steps import AddCard, Author
from buildberry.discover import Part
from buildberry.hearing.script import ScriptedHearing
from buildberry.places import REPO

from .conftest import free_port
from .test_call import Call, MeetingRoom

if TYPE_CHECKING:
    from .conftest import Program

pytestmark = pytest.mark.skipif("BUILDBERRY_CALL" not in os.environ, reason="BUILDBERRY_CALL isn't set")

HERE = Path(__file__).parent
PAGE = REPO / "meet-helper" / "tests" / "meet.html"
IN_THE_CALL = """
<script type="module">
// The call's microphone and speaker, and what the test asks for.
navigator.mediaDevices.getUserMedia({ audio: true }).then((stream) => {
  const context = new AudioContext();
  context.createMediaStreamSource(stream);
  const quiet = new GainNode(context, { gain: 0 });
  const sound = new OscillatorNode(context);
  sound.connect(quiet).connect(context.destination);
  sound.start();
  window.kept = [stream, context];
});
const visits = Number(localStorage.getItem("visits") ?? 0) + 1;
localStorage.setItem("visits", visits);
const test = new WebSocket(`wss://${location.host}/test`);
const tell = () => test.readyState === 1 && test.send(JSON.stringify({ ...meet, visits }));
meet.change = tell;
test.onopen = tell;
test.onmessage = ({ data }) => data === "reload" ? location.reload() : meet[data]();
</script>
"""


OLDER_ROOM = """
services:
  room:
    volumes:
      - ${PRETEND_MEET}/none.json:/etc/opt/chrome/policies/managed/addon.json:ro
"""
"""A room without the add-on, as they were before there was one."""

LED_HERE = """
services:
  room:
    volumes:
      - ${PRETEND_MEET}/way.json:/etc/opt/chrome/policies/managed/way.json:ro
"""
"""Chrome goes through the test's proxy, so a call's link works as it is, without the page's port in it."""

CALL = "https://meet.google.com/abc-defg-hij"


class Meet(Call):
    """The page, with what it last said about itself."""

    def __init__(self, folder: Path) -> None:
        super().__init__()
        self.now: dict[str, Any] = {}
        self.entry = "free"
        self._certificate, key = folder / "certificate.pem", folder / "key.pem"
        # It's also its own authority, so there's only this one to trust.
        subprocess.run(
            (
                *("openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes"),
                *("-days", "2", "-subj", "/CN=A made-up Google Meet", "-addext", "subjectAltName=DNS:meet.google.com"),
                *("-keyout", str(key), "-out", str(self._certificate)),
            ),
            check=True,
            capture_output=True,
        )
        pem = self._certificate.read_text()
        (folder / "trust.json").write_text(json.dumps({"CACertificates": ["".join(pem.split("\n")[1:-2])]}))
        self._tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self._tls.load_cert_chain(self._certificate, key)

    def _file(self, _: ServerConnection, request: Request) -> Response | None:
        if request.path == "/test":
            return None
        page = PAGE.read_text().replace("<script>", f"<script>window.entry = '{self.entry}';</script><script>", 1)
        body = (page + IN_THE_CALL).encode()
        headers = Headers({"Content-Type": "text/html", "Content-Length": str(len(body)), "Connection": "close"})
        return Response(HTTPStatus.OK, "OK", headers, body)

    async def _test(self, page: ServerConnection) -> None:
        self._page = page
        async for message in page:
            self.now = json.loads(message)
            self.here.set()
        self.here.clear()

    @asynccontextmanager
    async def open(self) -> AsyncIterator["Meet"]:
        async with serve(self._test, "127.0.0.1", self.port, process_request=self._file, ssl=self._tls):
            yield self

    @asynccontextmanager
    async def proxy(self) -> AsyncIterator[int]:
        """Leads `meet.google.com` to this page, and goes nowhere else."""

        async def carry(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
            with suppress(OSError):
                while piece := await reader.read(65536):
                    writer.write(piece)
                    await writer.drain()
            writer.close()

        async def lead(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
            try:
                request = await reader.readuntil(b"\r\n\r\n")
            except (OSError, asyncio.IncompleteReadError):
                return writer.close()
            if not request.startswith(b"CONNECT meet.google.com:443 "):
                writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                return writer.close()
            there, back = await asyncio.open_connection("127.0.0.1", self.port)
            writer.write(b"HTTP/1.1 200 OK\r\n\r\n")
            await asyncio.gather(carry(reader, back), carry(there, writer))

        server = await asyncio.start_server(lead, "127.0.0.1", 0)
        try:
            yield server.sockets[0].getsockname()[1]
        finally:
            server.close()

    async def do(self, what: str) -> None:
        assert self._page
        await self._page.send(what)

    async def until(self, seconds: float = 10, **wanted: object) -> None:
        """Wait until the page is so, and see that it stays so for a moment."""
        try:
            async with asyncio.timeout(seconds):
                while not wanted.items() <= self.now.items():  # noqa: ASYNC110
                    await asyncio.sleep(0.05)
        except TimeoutError:
            raise AssertionError(f"it's {self.now}, and not {wanted}") from None
        await asyncio.sleep(1.5)
        assert wanted.items() <= self.now.items(), self.now

    async def again(self, do: Callable[[], Any]) -> None:
        """The page is loaded again because of this, and somebody joins the call again."""
        visits = self.now["visits"]
        await do()
        await self.until(90, visits=visits + 1, joined=False, presses=0)
        await self.do("join")


async def service(program: "Program", state: str, says: str = "") -> None:
    def is_so() -> bool:
        now = program.services().get("meet-hand")
        return now is not None and now.state == state and says in now.note

    try:
        async with asyncio.timeout(20):
            while not is_so():  # noqa: ASYNC110
                await asyncio.sleep(0.2)
    except TimeoutError:
        raise AssertionError(f"it's {program.services().get('meet-hand')}") from None


async def test_the_hand_in_meet(start_program: Callable[..., "Program"], data: Path, tmp_path: Path) -> None:
    async def only_the_switch(_: Bus) -> None:
        await asyncio.Event().wait()

    port, meet = free_port(), Meet(tmp_path)
    hands = 0

    def start() -> "Program":
        return start_program(lambda _: ScriptedHearing(()), Part("hand", only_the_switch, ("hand",)), port=port)

    def raise_hand(program: "Program") -> None:
        nonlocal hands
        hands += 1
        hand = Hand(
            id=f"hand-{hands}", reason="left_open", record=None, card="card-a", lines=(), sentence="Kaun karega?"
        )
        program.bus.publish(HandUp(at=None, hand=hand))

    async def lower_hand(program: "Program") -> None:
        await program.ask("dismiss_hand", hand=f"hand-{hands}")

    async with meet.open():
        program = start()
        address = f"https://meet.google.com:{meet.port}/abc-defg-hij"
        files = f"compose.yml:{HERE / 'meet.yml'}"
        (tmp_path / "none.json").write_text("{}")
        (tmp_path / "older.yml").write_text(OLDER_ROOM)
        older, room = (
            MeetingRoom(program, meet, data, COMPOSE_FILE=these, PRETEND_MEET=str(tmp_path), ROOM_OPENS=address)
            for these in (f"{files}:{tmp_path / 'older.yml'}", files)
        )
        try:
            async with program:
                await older.do("start")
                await older.until_it_works(meet)
                await service(program, "slow", "add-on for it doesn't run")
                await older.do("stop")

                # The add-on is new to this Chrome, which has the page open before it has the add-on.
                meet.here.clear()
                await room.do("start")
                await room.until_it_works(meet)
                await service(program, "slow", "can't be found")  # nobody has joined yet
                await meet.do("join")
                await service(program, "ok")
                await program.start_meeting("meet")
                card = AddCard(card="card-a", kind="question", text="Kaun karega?")
                program.bus.publish(StepsProposed(author=Author(kind="agent"), lines=(), actions=(card,)))

                # Up and down with the program's hand.
                raise_hand(program)
                await meet.until(up=True, presses=1)
                await lower_hand(program)
                await meet.until(up=False, presses=2)

                # A person was faster, both times.
                await meet.do("personPresses")
                await meet.until(up=True, presses=2)
                raise_hand(program)
                await asyncio.sleep(2)
                await meet.until(up=True, presses=2)
                await meet.do("personPresses")
                await meet.until(up=False, presses=2)
                await lower_hand(program)
                await asyncio.sleep(2)
                await meet.until(up=False, presses=2)

                # The page is loaded again while the hand is up.
                raise_hand(program)
                await meet.until(up=True, presses=3)
                await meet.again(lambda: meet.do("reload"))
                await meet.until(up=True, presses=1)

                # Chrome closes, and starts again by itself.
                await meet.again(lambda: room.inside("pkill", "-o", "chrome"))
                await meet.until(up=True, presses=1)

            # The program is away for longer than a moment, and then there's the same hand again.
            await meet.until(15, up=False, presses=2)
            async with start() as program:
                await meet.until(up=True, presses=3)
                await lower_hand(program)
                await meet.until(up=False, presses=4)

                # Google has changed its page. The board's hand goes up all the same.
                await meet.do("rename")
                await service(program, "slow", "can't be found")
                raise_hand(program)
                await program.until(HandUp)
                await meet.until(up=False, presses=4)
                await meet.do("join")
                await meet.until(up=True, presses=5)
                await service(program, "ok")

                # The whole room is started again.
                await room.do("stop")
                await meet.again(lambda: room.do("start"))
                await meet.until(up=True, presses=1)
                await service(program, "ok")
                await program.ask("end_meeting")
                await meet.until(15, up=False, presses=2)
                assert not meet.now["pressedForOthers"]
        finally:
            await room.do("stop")


async def test_joining_a_call(start_program: Callable[..., "Program"], data: Path, tmp_path: Path) -> None:
    program, meet = start_program(lambda _: ScriptedHearing(())), Meet(tmp_path)
    room = MeetingRoom(
        program,
        meet,
        data,
        COMPOSE_FILE=f"compose.yml:{HERE / 'meet.yml'}:{tmp_path / 'led.yml'}",
        PRETEND_MEET=str(tmp_path),
        ROOM_OPENS="https://meet.google.com/",
    )
    (tmp_path / "led.yml").write_text(LED_HERE)
    tries = 0

    async with (
        program,
        meet.open(),
        meet.proxy() as proxy,
        httpx2.AsyncClient(base_url=f"http://127.0.0.1:{program.port}") as page,
    ):
        (tmp_path / "way.json").write_text(
            json.dumps({"ProxySettings": {"ProxyMode": "fixed_servers", "ProxyServer": f"127.0.0.1:{proxy}"}})
        )

        async def bring() -> None:
            nonlocal tries
            tries += 1
            wish = {"request": f"try-{tries}", "call": CALL, "title": "Order service", "everyone_agreed": True}
            answer = await page.post("/api/call", json=wish | {"people": ["Asha"], "words": []})
            assert answer.status_code == 200, answer.text

        async def until(state: str, problem: str | None = None) -> None:
            now: dict[str, Any] | None = None
            try:
                async with asyncio.timeout(30):
                    while now is None or (now["state"], now["problem"]) != (state, problem):
                        await asyncio.sleep(0.1)
                        now = (await page.get("/api/call")).json()["way"]
            except TimeoutError:
                raise AssertionError(f"it's {now}, and not {state} {problem}") from None

        try:
            await room.do("start")
            await room.until_it_works(meet)
            # Without a request it stays out, although this page has the button too.
            await meet.until(joined=False, joinPresses=0)

            # The host says no, and nobody is there the next time.
            meet.entry = "ask"
            await bring()
            await until("asking")
            await meet.until(joined=False, joinPresses=1)
            await meet.do("deny")
            await until("problem", "refused")
            await bring()
            await until("asking")
            await meet.do("nobody")
            await until("problem", "not_let_in")

            for entry, problem in (("guest", "signed_out"), ("wrong", "wrong_link")):
                meet.entry = entry
                await bring()
                await until("problem", problem)
            assert (await page.get("/api/meetings")).json() == []

            # Somebody changes their mind while it asks.
            meet.entry = "ask"
            await bring()
            await until("asking")
            await page.delete(f"/api/call/try-{tries}")
            await meet.until(15, joined=False, joinPresses=0)

            # It's let in, and then the meeting is on.
            await bring()
            await until("asking")
            await meet.do("join")
            meeting = (await program.until(MeetingStarted)).meeting
            assert (meeting.mode, meeting.title, meeting.people) == ("meet", "Order service", ("Asha",))
            assert (await page.get("/api/call")).json() == {"way": None, "on": {"meeting": meeting.id, "call": CALL}}
            await meet.until(joined=True, joinPresses=1)
            await program.ask("end_meeting")
        finally:
            await room.do("stop")
