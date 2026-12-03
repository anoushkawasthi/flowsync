"""The real program, a real Chrome with a made-up microphone, and a line between them that can be cut."""

# ruff: noqa: ASYNC110, ASYNC220
# Chrome and the web server can only be asked again and again whether they're there yet.

import asyncio
import json
import os
import re
import shutil
import signal
import socket
import subprocess
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import suppress
from functools import partial
from pathlib import Path
from typing import Any, Self

import pytest
import uvicorn
from websockets.asyncio.client import ClientConnection, connect

from buildberry.bus import Bus, Subscription
from buildberry.contracts.base import Pattern
from buildberry.contracts.events import Meeting, ServiceHealth
from buildberry.contracts.inside import MeetingStarted
from buildberry.discover import Part
from buildberry.hearing.base import Hearing
from buildberry.hub.engine import HubSettings
from buildberry.hub.server import make_app
from buildberry.places import CONTRACTS, REPO
from buildberry.sound import part
from buildberry.sound.socket import SoundLine, line_of

SOUND = REPO / "site" / "src" / "lib" / "sound"
TYPES_OFF = (
    'const { stripTypeScriptTypes } = require("node:module"); const fs = require("node:fs");'
    'process.stdout.write(stripTypeScriptTypes(fs.readFileSync(0, "utf8"), { mode: "transform" }));'
)


def free_port() -> int:
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port: int = free.getsockname()[1]
        return port


def find_chrome() -> str | None:
    """The newest one that Playwright has put on this computer, or an installed one."""
    cache = Path.home() / ".cache" / "ms-playwright"
    for name in ("chromium_headless_shell-*/*/*headless*shell", "chromium-*/*/chrome"):
        if found := sorted(cache.glob(name)):
            return str(found[-1])
    names = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")
    return next(filter(None, map(shutil.which, names)), None)


def javascript(path: Path) -> str:
    command = ["node", "--no-warnings", "-e", TYPES_OFF]
    return subprocess.run(command, input=path.read_text(), capture_output=True, text=True, check=True).stdout


@pytest.fixture(scope="session")
def site(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A page with nothing on it but the site's sound code, as `TableSound`."""
    folder = tmp_path_factory.mktemp("site")
    (folder / "sound").mkdir()
    (folder / "contracts").mkdir()
    names = {"@buildberry/contracts": "/contracts/index.js"}
    for file in SOUND.glob("*.ts"):
        (folder / "sound" / f"{file.stem}.js").write_text(javascript(file))
        names[f"/sound/{file.stem}"] = f"/sound/{file.stem}.js"
    types = javascript(CONTRACTS / "ts" / "index.ts").replace("../brand.json", "./brand.json")
    (folder / "contracts" / "index.js").write_text(types)
    shutil.copy(CONTRACTS / "brand.json", folder / "contracts")
    (folder / "index.html").write_text(
        f"""<!doctype html><title>Sound</title><script type="importmap">{json.dumps({"imports": names})}</script>
        <script type="module">
          import {{ TableSound, soundAddress }} from "/sound/table";
          // The browser's cleaning changes the sound. Without it, what arrives can be compared with what was played.
          const open = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
          let plugged = true, tracks = [];
          navigator.mediaDevices.getUserMedia = async (wanted) => {{
            if (!plugged) throw new DOMException("none", "NotFoundError");
            window.wanted = wanted.audio;
            const off = {{ echoCancellation: false, noiseSuppression: false, autoGainControl: false }};
            const cleaned = location.hash === "#cleaned" ? {{}} : off;
            const stream = await open({{ audio: {{ ...wanted.audio, ...cleaned }} }});
            tracks = stream.getTracks();
            return stream;
          }};
          window.plug = (now) => {{
            plugged = now;
            for (const track of now ? [] : tracks) track.dispatchEvent(new Event("ended"));
            navigator.mediaDevices.dispatchEvent(new Event("devicechange"));
          }};
          // What the microphone gives is noted before the site's code has it, to compare it with what was saved.
          window.given = [];
          const note = `registerProcessor("note", class extends AudioWorkletProcessor {{
            process([input]) {{
              if (input[0]) this.port.postMessage(input[0].slice());
              return true;
            }}
          }});`;
          const noteAddress = URL.createObjectURL(new Blob([note], {{ type: "text/javascript" }}));
          const addModule = AudioWorklet.prototype.addModule;
          AudioWorklet.prototype.addModule = async function (address) {{
            await addModule.call(this, noteAddress);
            await addModule.call(this, address);
          }};
          window.givenAsText = () => {{
            const samples = given.flatMap((some) => Array.from(some, (one) => Math.round(one * 32767)));
            const bytes = new Uint8Array(Int16Array.from(samples).buffer);
            let text = "";
            for (let i = 0; i < bytes.length; i += 8192) text += String.fromCharCode(...bytes.subarray(i, i + 8192));
            return btoa(text);
          }};
          // What goes to the speaker can be looked at on the way.
          const connect = AudioNode.prototype.connect;
          AudioNode.prototype.connect = function (to, ...more) {{
            if (this instanceof MediaStreamAudioSourceNode) {{
              const noting = new AudioWorkletNode(this.context, "note", {{ channelCount: 1, numberOfOutputs: 0 }});
              noting.port.onmessage = ({{ data }}) => given.push(data);
              connect.call(this, noting);
            }}
            if (to === this.context.destination && this.context.sampleRate === 24000) {{
              window.ear = new AnalyserNode(this.context, {{ fftSize: 2048 }});
              connect.call(this, window.ear);
            }}
            return connect.call(this, to, ...more);
          }};
          window.loud = () => {{
            const last = new Float32Array(ear.fftSize);
            ear.getFloatTimeDomainData(last);
            return Math.max(...last);
          }};
          window.shown = [];
          window.sound = new TableSound(soundAddress, () => window.page ?? null);
          sound.watch(() => shown.push(structuredClone(sound.now())));
        </script>"""
    )
    return folder


class Line:
    """Passes everything on to the program, as the network does, until it's cut."""

    def __init__(self, program: int) -> None:
        self.port = free_port()
        self._program = program
        self._up = asyncio.Event()
        self._up.set()
        self._running: set[asyncio.Task[None]] = set()

    async def start(self) -> None:
        self._server = await asyncio.start_server(self._open, "127.0.0.1", self.port)

    def cut(self) -> None:
        """As with the Wi-Fi off: nothing gets through, and neither side is told."""
        self._up.clear()

    def mend(self) -> None:
        """What was on its way still arrives, as it does when TCP sends it again."""
        self._up.set()

    async def close(self) -> None:
        self._server.close()
        for task in self._running:
            task.cancel()
        await asyncio.gather(*self._running, return_exceptions=True)

    async def _open(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await self._up.wait()
        there, back = await asyncio.open_connection("127.0.0.1", self._program)
        for source, target in ((reader, back), (there, writer)):
            task = asyncio.create_task(self._pass_on(source, target))
            self._running.add(task)
            task.add_done_callback(self._running.discard)

    async def _pass_on(self, source: asyncio.StreamReader, target: asyncio.StreamWriter) -> None:
        with suppress(ConnectionError):
            while some := await source.read(65536):
                await self._up.wait()
                target.write(some)
                await target.drain()
        target.close()


class Program:
    """The whole program in this process, with the real web server."""

    def __init__(self, site: Path, hearing: Callable[[Meeting], Hearing], *more: Part, port: int | None = None) -> None:
        """`port` is for a program that's started again."""
        port = port or free_port()
        self.line = Line(port)
        pages = f"http://localhost:{self.line.port}"
        settings = HubSettings(port=port, pages=pages, last_words_seconds=3, busy_load=1000, busy_memory_mb=0)
        sound = Part("sound", partial(part.run, hearing=hearing), part.FEATURES)
        self._app = make_app(settings, [sound, *more], site=site)
        self._server = uvicorn.Server(uvicorn.Config(self._app, host="127.0.0.1", port=port, log_config=None))
        self.address = pages
        self.port = port

    async def __aenter__(self) -> Self:
        self._serving = asyncio.create_task(self._server.serve())
        while not self._server.started:
            await asyncio.sleep(0.02)
        await self.line.start()
        self.bus: Bus = self._app.state.bus
        self.sound: SoundLine = line_of(self.bus)
        self.said: Subscription[Any] = self.bus.subscribe(Pattern)
        return self

    async def __aexit__(self, *_: object) -> None:
        self.line.mend()
        self._server.should_exit = True
        await self.line.close()
        await self._serving

    async def until[M: Pattern](
        self, kind: type[M], right: Callable[[M], bool] = lambda _: True, seconds: float = 20
    ) -> M:
        """Read what's published as far as this."""
        async with asyncio.timeout(seconds):
            async for message in self.said:
                if isinstance(message, kind) and right(message):
                    return message
        raise AssertionError("the program stopped")

    def services(self) -> dict[str, ServiceHealth]:
        return {one.name: one for one in self._app.state.engine.health().services}

    async def ask(self, kind: str, **values: object) -> None:
        async with connect(f"ws://127.0.0.1:{self.port}/api/live") as page:
            await page.send(json.dumps({"type": kind, "request": os.urandom(8).hex(), **values}))
            await asyncio.sleep(0.1)

    async def start_meeting(self, mode: str = "table") -> Meeting:
        await self.ask("start_meeting", mode=mode, title="At the table", everyone_agreed=True)
        return (await self.until(MeetingStarted)).meeting


class Page:
    """One tab of a Chrome of its own."""

    def __init__(self, browser: subprocess.Popen[bytes], wire: ClientConnection) -> None:
        self._browser = browser
        self._wire = wire
        self._number = 0

    async def send(self, method: str, **parameters: object) -> Any:
        self._number += 1
        await self._wire.send(json.dumps({"id": self._number, "method": method, "params": parameters}))
        while (answer := json.loads(await self._wire.recv())).get("id") != self._number:
            pass
        assert "error" not in answer, answer
        return answer["result"]

    async def run(self, script: str) -> Any:
        """The value of this script, after waiting for it."""
        done = await self.send(
            "Runtime.evaluate", expression=script, awaitPromise=True, returnByValue=True, userGesture=True
        )
        assert "exceptionDetails" not in done, done
        return done["result"].get("value")

    async def until(self, script: str, seconds: float = 20) -> None:
        async with asyncio.timeout(seconds):
            while not await self.run(script):
                await asyncio.sleep(0.05)

    async def go(self, address: str) -> None:
        await self.send("Page.navigate", url=address)
        await self.until("window.sound !== undefined")

    async def close(self) -> None:
        await self._wire.close()
        with suppress(ProcessLookupError):
            os.killpg(self._browser.pid, signal.SIGKILL)
        self._browser.wait()


async def reach(profile: Path) -> ClientConnection:
    """The way into the tab of the Chrome that was just started with this folder."""
    port_file = profile / "DevToolsActivePort"
    async with asyncio.timeout(60):
        while not (port_file.exists() and re.match(r"\d+\n.", port_file.read_text())):
            await asyncio.sleep(0.05)
        port, path = port_file.read_text().split()
        async with connect(f"ws://127.0.0.1:{port}{path}", max_size=None) as whole:
            await whole.send(json.dumps({"id": 1, "method": "Target.getTargets"}))
            targets = json.loads(await whole.recv())["result"]["targetInfos"]
            tab = next(target["targetId"] for target in targets if target["type"] == "page")
        return await connect(f"ws://127.0.0.1:{port}/devtools/page/{tab}", max_size=None)


type OpenChrome = Callable[..., Awaitable[Page]]


@pytest.fixture
async def open_chrome(tmp_path: Path) -> AsyncIterator[OpenChrome]:
    """Opens a page in a new Chrome whose microphone plays a sound file, once."""
    chrome = find_chrome()
    if chrome is None or shutil.which("node") is None:
        pytest.skip("it needs Chrome and Node")
    pages: list[Page] = []

    async def open_page(address: str, says: Path) -> Page:
        profile = tmp_path / f"chrome-{len(pages)}"
        options = (
            "--headless",
            "--no-sandbox",
            "--disable-gpu",
            "--no-first-run",
            "--remote-debugging-port=0",
            "--use-fake-ui-for-media-stream",
            "--use-fake-device-for-media-stream",
            f"--use-file-for-fake-audio-capture={says}%noloop",
            f"--user-data-dir={profile}",
        )
        browser = subprocess.Popen([chrome, *options, "about:blank"], stderr=subprocess.DEVNULL, start_new_session=True)
        wire = await reach(profile)
        pages.append(Page(browser, wire))
        await pages[-1].go(address)
        return pages[-1]

    yield open_page
    for page in pages:
        await page.close()


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Saved sound goes into a temporary folder, and no key is a real one."""
    folder = tmp_path / "data"
    monkeypatch.setenv("BUILDBERRY_DATA", str(folder))
    monkeypatch.setenv("BUILDBERRY_SOUND_ROOM_PORT", str(free_port()))  # a room that's really there isn't looked at
    for service in ("CLAUDE", "SARVAM", "SONIOX"):
        monkeypatch.setenv(f"BUILDBERRY_{service}_KEY", f"made-up-{service.lower()}-key")
    yield folder


@pytest.fixture
def start_program(site: Path) -> Callable[..., Program]:
    return partial(Program, site)


type StartRoom = Callable[[str, int], Awaitable["Room"]]


class Room(Page):
    """A tab of the Chrome in the pretend room."""

    def say(self, file: Path) -> None:
        """Let a person in the room say this."""
        assert self._browser.stdin
        self._browser.stdin.write(f"{file}\n".encode())
        self._browser.stdin.flush()

    async def close(self) -> None:
        await self._wire.close()
        assert self._browser.stdin
        self._browser.stdin.close()  # the container ends by itself
        self._browser.wait(timeout=30)


@pytest.fixture
async def start_room(tmp_path: Path) -> AsyncIterator[StartRoom]:
    rooms: list[Room] = []

    async def start(address: str, echo: int) -> Room:
        for old in rooms:
            await old.close()
        rooms.clear()
        profile = tmp_path / f"room-{os.urandom(4).hex()}"
        profile.mkdir()
        here = Path(__file__).parent
        command = (
            *("docker", "run", "--rm", "-i", "--init", "--network=host", "--cpus=3", "--memory=2g", "--shm-size=512m"),
            *("--cpu-shares=4096", "--ulimit=rtprio=99", "--ulimit=nice=31"),  # so the server's other work isn't heard
            *(f"--user={os.getuid()}:{os.getgid()}", f"--volume={tmp_path}:{tmp_path}", f"--volume={here}:{here}:ro"),
            *(f"--label=com.docker.compose.project={os.environ.get('COMPOSE_PROJECT_NAME', 'buildberry-test')}",),
            *("--entrypoint=bash", os.environ["BUILDBERRY_ROOM_IMAGE"], str(here / "room.sh"), str(profile), str(echo)),
        )
        browser = subprocess.Popen(command, stdin=subprocess.PIPE)
        rooms.append(Room(browser, await reach(profile)))
        await rooms[-1].go(address)
        return rooms[-1]

    yield start
    for room in rooms:
        await room.close()
