"""The private view: the agent's browser in a web page, behind a password. At `/health` it says how the room is doing.

It listens only on the server itself. The page shows a browser that's signed in to Google, so everything but the sign-in
needs the password. It's in a file that only its owner can open, and never in an address, a log or a process list.
"""

import array
import asyncio
import hashlib
import hmac
import io
import json
import math
import os
import time
import wave
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import suppress
from pathlib import Path
from typing import Any

from aiohttp import WSMsgType, web
from pydantic import BaseModel, ValidationError

from buildberry.brand import brand
from buildberry.sound.room import BridgeStatus, CallStatus, HandStatus, RoomStatus

HERE = Path(__file__).parent
RUN = Path(os.environ["XDG_RUNTIME_DIR"])
SCREEN = RUN / "screen"
BRIDGE = RUN / "bridge.json"
HAND = RUN / "hand.json"
CALL = RUN / "call.json"
CGROUP = Path("/sys/fs/cgroup")
PASSWORD = Path(os.environ.get("ROOM_PASSWORD_FILE", "/run/password")).read_text().strip()
COOKIE = "meeting_room"
TOKEN = hmac.new(PASSWORD.encode(), b"meeting-room", hashlib.sha256).hexdigest()

LOOK_SECONDS = 2.0
GONE_SECONDS = 5.0
"""The bridge and `hand.py` write down every second how they're doing. After this long without a word they're gone."""
MOST_WAITING = 5
"""How many tries of the password can wait. They're looked at one by one, and each wrong one makes the wait longer."""
LONGEST_WAIT = 30.0

PAGE = (
    (HERE / "web/index.html")
    .read_text()
    .replace("{product}", brand().product.name)
    .replace("{agent}", brand().agent.name)
)


async def output(*command: str) -> str:
    process = await asyncio.create_subprocess_exec(
        *command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
    )
    said, _ = await process.communicate()
    return said.decode()


def test_sound() -> bytes:
    """Two soft notes, so people in the call can say whether they hear the agent."""
    rate, sound = 48_000, array.array("h")
    for pitch, seconds in ((440.0, 0.35), (660.0, 0.6)):
        length = int(rate * seconds)
        for at in range(length):
            loud = min(at / 960, 1.0) * (1 - at / length) ** 2
            sound.append(int(9000 * loud * math.sin(2 * math.pi * pitch * at / rate)))
    file = io.BytesIO()
    with wave.open(file, "wb") as written:
        written.setparams((1, 2, rate, 0, "NONE", ""))
        written.writeframes(sound.tobytes())
    return file.getvalue()


class Room:
    """What the page and the program are told about the room."""

    def __init__(self) -> None:
        self.levels = {"call": 0.0, "agent": 0.0}
        self.status = RoomStatus(
            chrome=False, screen=False, bridge=None, speaker=False, microphone=False, quiet_seconds=0
        )
        self.usage = ""
        self._heard_at = time.monotonic()
        self._test = test_sound()
        self._playing: asyncio.Task[None] | None = None

    async def watch_level(self, key: str, device: str) -> None:
        """Keep how loud each 100 ms is, from 0 for silence to 1 for as loud as it gets."""
        while True:
            command = ("parec", f"--device={device}", "--raw", "--format=s16le", "--rate=16000", "--channels=1")
            process = await asyncio.create_subprocess_exec(
                *command, "--latency-msec=50", stdout=asyncio.subprocess.PIPE
            )
            assert process.stdout
            try:
                while True:
                    block = array.array("h", await process.stdout.readexactly(3200))
                    peak = max(max(block), -min(block))
                    self.levels[key] = round(min(max(1 + math.log10(peak / 32768) / 3, 0), 1), 3) if peak else 0.0
                    if peak and key == "call":
                        self._heard_at = time.monotonic()
            except asyncio.IncompleteReadError:
                self.levels[key] = 0.0
                await asyncio.sleep(1)
            finally:
                if process.returncode is None:
                    process.kill()
                await process.wait()

    async def watch_status(self) -> None:
        used, at = self._processor(), time.monotonic()
        while True:
            self.status = await self._look()
            await asyncio.sleep(LOOK_SECONDS)
            now, then = self._processor(), time.monotonic()
            memory = int((CGROUP / "memory.current").read_text()) / 1e9
            self.usage = f"{memory:.1f} GB of memory and {(now - used) / (then - at):.1f} processor threads in use"
            used, at = now, then

    @staticmethod
    def _processor() -> float:
        return int((CGROUP / "cpu.stat").read_text().split()[1]) / 1e6

    async def _look(self) -> RoomStatus:
        speaker = await self._chrome_uses("sink-inputs", "sinks", "ears")
        if not speaker:
            self._heard_at = time.monotonic()
        return RoomStatus(
            chrome=bool(await output("pgrep", "-f", "user-data-dir=/data/profile")),
            screen=SCREEN.exists(),
            bridge=self._last_word(BRIDGE, BridgeStatus),
            speaker=speaker,
            microphone=await self._chrome_uses("source-outputs", "sources", "microphone"),
            quiet_seconds=round(time.monotonic() - self._heard_at, 1),
            hand=self._last_word(HAND, HandStatus),
        )

    def call(self) -> CallStatus | None:
        """How far the browser is on its way into a call, as of now: people wait for it."""
        return self._last_word(CALL, CallStatus)

    @staticmethod
    def _last_word[Status: BaseModel](file: Path, kind: type[Status]) -> Status | None:
        """What was written down there, if that's still going on."""
        with suppress(OSError, ValidationError):
            if time.time() - file.stat().st_mtime < GONE_SECONDS:
                return kind.model_validate_json(file.read_bytes())
        return None

    @staticmethod
    async def _chrome_uses(streams: str, devices: str, name: str) -> bool:
        """Whether Chrome plays into this device, or hears it."""
        with suppress(ValueError, KeyError):
            index = {
                one["name"]: one["index"] for one in json.loads(await output("pactl", "-f", "json", "list", devices))
            }
            return any(
                one[devices[:-1]] == index[name] and "Chrom" in one["properties"].get("application.name", "")
                for one in json.loads(await output("pactl", "-f", "json", "list", streams))
            )
        return False

    def play_test_sound(self) -> None:
        if self._playing is None or self._playing.done():
            self._playing = asyncio.create_task(self._play())

    async def _play(self) -> None:
        process = await asyncio.create_subprocess_exec(
            "paplay", "--device=mouth", "/dev/stdin", stdin=asyncio.subprocess.PIPE
        )
        await process.communicate(self._test)

    def shown(self) -> dict[str, Any]:
        state, what = self._words()
        return {"state": state, "what": what, "levels": self.levels, "usage": self.usage}

    def _words(self) -> tuple[str, str]:
        agent, product = brand().agent.name, brand().product.name
        status = self.status
        if not status.works or status.bridge is None:
            return "Starting", "The room isn't complete yet. This takes a few seconds."
        if not status.bridge.program:
            return f"No {product}", f"The room can't reach {product}. Check that it's running."
        if status.bridge.problem:
            return "Not heard", status.bridge.problem
        if not status.speaker:
            way = room.call()
            if way and way.state == "asking":
                return "Asking to join", f"Somebody in the call has to let {agent} in."
            if way and way.state:
                return "Opening a call", f"{agent} joins by itself when the meeting is started from its call."
            return "Not in a call", "Start the meeting with the call's link on the board, or join here by hand."
        if not status.microphone:
            return "No microphone", f"People can't hear {agent}. Allow the microphone in the browser."
        if not status.bridge.meeting:
            return "In the call", f"{agent} listens as soon as somebody starts the meeting on the board."
        return "Listening", f"{agent} hears the call, and people can hear {agent}."


room = Room()
routes = web.RouteTableDef()

type Handler = Callable[[web.Request], Awaitable[web.StreamResponse]]


@web.middleware
async def guard(request: web.Request, handler: Handler) -> web.StreamResponse:
    """Everything but the empty page, its files and the sign-in needs the password's cookie."""
    origin = request.headers.get("Origin")
    if origin and origin.split("://", 1)[-1] != request.host:
        raise web.HTTPForbidden(text="Another website asked for it.")
    everyone = request.path in ("/", "/login", "/health") or request.path.startswith(("/web/", "/novnc/"))
    if not everyone and not hmac.compare_digest(request.cookies.get(COOKIE, "").encode(), TOKEN.encode()):
        raise web.HTTPUnauthorized(text="Sign in first.")
    response = await handler(request)
    if not response.prepared:
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
    return response


@routes.get("/")
async def index(_: web.Request) -> web.Response:
    return web.Response(text=PAGE, content_type="text/html")


@routes.get("/health")
async def health(_: web.Request) -> web.Response:
    status = room.status.model_copy(update={"call": room.call()})
    return web.Response(
        text=status.model_dump_json(), content_type="application/json", status=200 if status.works else 503
    )


class Door:
    """Looks at one password at a time. Whoever guesses waits longer and longer, and so does everybody behind them."""

    def __init__(self) -> None:
        self._one_at_a_time = asyncio.Lock()
        self._waiting = 0
        self._wrong = 0

    async def opens(self, given: str) -> bool:
        if self._waiting >= MOST_WAITING:
            raise web.HTTPTooManyRequests(text="Too many tries at once. Wait a minute.")
        self._waiting += 1
        try:
            async with self._one_at_a_time:
                if hmac.compare_digest(given.encode(), PASSWORD.encode()):
                    self._wrong = 0
                    return True
                self._wrong += 1
                await asyncio.sleep(min(2.0 ** (self._wrong - 1), LONGEST_WAIT))
                return False
        finally:
            self._waiting -= 1


door = Door()


@routes.post("/login")
async def login(request: web.Request) -> web.Response:
    if not await door.opens((await request.text()).strip()):
        raise web.HTTPUnauthorized(text="That password isn't right.")
    response = web.Response(text="ok")
    secure = request.headers.get("X-Forwarded-Proto") == "https"
    response.set_cookie(COOKIE, TOKEN, httponly=True, samesite="Strict", secure=secure, max_age=30 * 86400)
    return response


@routes.get("/signed-in")
async def signed_in(_: web.Request) -> web.Response:
    return web.Response(text="ok")


@routes.post("/test-sound")
async def play_test_sound(_: web.Request) -> web.Response:
    room.play_test_sound()
    return web.Response(text="ok")


async def send_while_open(socket: web.WebSocketResponse, send: Callable[[], Awaitable[None]]) -> None:
    with suppress(ConnectionError):
        await send()
    await socket.close()


@routes.get("/events")
async def events(request: web.Request) -> web.WebSocketResponse:
    socket = web.WebSocketResponse(heartbeat=20)
    await socket.prepare(request)

    async def send() -> None:
        while not socket.closed:
            await socket.send_json(room.shown())
            await asyncio.sleep(0.1)

    sending = asyncio.create_task(send_while_open(socket, send))
    try:
        async for _ in socket:
            pass
    finally:
        sending.cancel()
    return socket


@routes.get("/screen")
async def screen(request: web.Request) -> web.WebSocketResponse:
    """Carry the browser's screen between the page and the screen's socket file."""
    reader, writer = await asyncio.open_unix_connection(SCREEN)
    socket = web.WebSocketResponse(heartbeat=20, protocols=("binary",), compress=False)
    await socket.prepare(request)

    async def send() -> None:
        while data := await reader.read(65536):
            await socket.send_bytes(data)

    sending = asyncio.create_task(send_while_open(socket, send))
    try:
        async for message in socket:
            if message.type == WSMsgType.BINARY:
                writer.write(message.data)
                await writer.drain()
    except ConnectionError:
        pass
    finally:
        sending.cancel()
        writer.close()
    return socket


async def watch(_: web.Application) -> AsyncIterator[None]:
    work = (
        room.watch_level("call", "ears.monitor"),
        room.watch_level("agent", "microphone"),
        room.watch_status(),
    )
    tasks = [asyncio.create_task(one) for one in work]
    yield
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


app = web.Application(middlewares=[guard], client_max_size=10_000)
app.add_routes(routes)
app.router.add_static("/web/", HERE / "web")
if __name__ == "__main__":
    app.router.add_static("/novnc/", "/opt/novnc")
    app.cleanup_ctx.append(watch)
    port = int(os.environ["ROOM_PORT"])
    web.run_app(app, host="127.0.0.1", port=port, access_log=None, shutdown_timeout=2, print=None)
