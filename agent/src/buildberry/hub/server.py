"""The web addresses: the live connection, what was saved, and the site. Everything is on one port.

It listens only on this machine. To open it from elsewhere, something in front of it has to pass requests on, and the
setting `pages` has to name the address that people then open. A browser always says which site a page came from, so
another website that's open in the same browser is refused. The `Host` header is checked too, because a website can
give its own name this machine's address. No other website can show the pages in a frame either: only our own pages can,
and those of a browser extension.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn
from fastapi import FastAPI, Request
from fastapi.exceptions import HTTPException
from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import HTTPConnection
from starlette.responses import PlainTextResponse, Response
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .. import discover
from ..brand import brand
from ..bus import Bus
from ..contracts.events import ServiceHealth
from ..places import REPO
from ..settings import SettingsError
from .engine import Engine, HubSettings
from .store import Store

log = logging.getLogger(__name__)

ADDRESS = "127.0.0.1"
SITE = REPO / "site" / "out"
BIGGEST_MESSAGE = 1_000_000
"""The most bytes a page may send in one message."""
FRAMES = "frame-ancestors 'self' chrome-extension:"
"""Who may show a page in a frame, as the browser reads it."""


def allowed_pages(settings: HubSettings) -> frozenset[str]:
    """Every address the pages may be opened at, as a browser writes it in the `Origin` header."""
    pages = {f"http://{ADDRESS}:{settings.port}", f"http://localhost:{settings.port}"}
    for page in settings.pages.split():
        parts = urlsplit(page)
        if parts.scheme not in ("http", "https") or not parts.netloc or page != f"{parts.scheme}://{parts.netloc}":
            raise SettingsError(f"`pages` in hub.toml takes addresses such as https://name.example.ts.net, not {page}.")
        pages.add(page.lower())
    return frozenset(pages)


class OnlyOurPages:
    """Refuses a request for another host name, and a connection, change or frame that another website asks for."""

    def __init__(self, app: ASGIApp, pages: frozenset[str]) -> None:
        self._app = app
        self._pages = pages
        self._hosts = {urlsplit(page).netloc for page in pages}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self._app(scope, receive, send)
            return

        async def send_framed(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["Content-Security-Policy"] = FRAMES
            await send(message)

        wrong = self._what_is_wrong(scope)
        if wrong is None:
            await self._app(scope, receive, send_framed)
            return
        log.warning("refused %s: %s", scope["path"], wrong)
        if scope["type"] == "websocket":
            await receive()
            await send({"type": "websocket.close", "code": 1008, "reason": wrong})
        else:
            await PlainTextResponse(f"Refused: {wrong}.\n", 403)(scope, receive, send)

    def _what_is_wrong(self, scope: Scope) -> str | None:
        headers = Headers(scope=scope)
        hosts = headers.getlist("host")
        if len(hosts) != 1 or hosts[0].lower() not in self._hosts:
            return "this program doesn't answer to that host name"
        changes = scope["type"] == "websocket" or scope["method"] not in ("GET", "HEAD", "OPTIONS")
        # A program that isn't a browser sends no origin. No website can leave it out.
        if changes and any(origin.lower() not in self._pages for origin in headers.getlist("origin")):
            return "another website asked for it"
        return None


class Site(StaticFiles):
    """The built site, if there is one."""

    def __init__(self, folder: Path) -> None:
        super().__init__(directory=folder, html=True, check_dir=False)
        self._folder = folder

    async def get_response(self, path: str, scope: Scope) -> Response:
        if not self._folder.is_dir():
            return PlainTextResponse(f"{brand().product.name} is running. Its site isn't built yet.\n")
        page = f"{path}.html"
        if self.lookup_path(page)[1]:  # `/meetings` is `meetings.html`, as the site's build names it
            path = page
        response = await super().get_response(path, scope)
        if not path.startswith("_next/static/"):  # only those have a new name whenever they change
            response.headers["Cache-Control"] = "no-cache"
        return response


def engine_of(connection: HTTPConnection) -> Engine:
    """The running engine, for a file in `routes/`: `Annotated[Engine, Depends(engine_of)]`.

    Such a function has to be `async`, because the engine belongs to one thread.
    """
    engine = connection.app.state.engine
    assert isinstance(engine, Engine)
    return engine


async def bus_of(connection: HTTPConnection) -> Bus:
    """The running program's bus, for a file in `routes/` whose messages aren't the engine's."""
    bus = connection.app.state.bus
    assert isinstance(bus, Bus)
    return bus


async def _run_part(part: discover.Part, bus: Bus) -> None:
    """One part that fails doesn't take the others with it."""
    try:
        await part.run(bus)
    except Exception:
        log.exception("the part `%s` stopped", part.name)
        note = "It stopped because of a mistake in the program. Start the program again."
        bus.publish(ServiceHealth(name=part.name, label=part.name.capitalize(), state="down", note=note))


def make_app(
    settings: HubSettings, parts: Iterable[discover.Part] = (), site: Path = SITE, data: Path | None = None
) -> FastAPI:
    """The whole program with these parts, ready to be served."""
    parts = tuple(parts)
    features = tuple(dict.fromkeys(feature for part in parts for feature in part.features))

    @asynccontextmanager
    async def running(app: FastAPI) -> AsyncIterator[None]:
        store, bus = Store(data), Bus()
        app.state.bus = bus
        app.state.data = data
        app.state.engine = engine = Engine(bus, store, settings, features)
        tasks = [asyncio.create_task(_run_part(part, bus), name=part.name) for part in parts]
        await asyncio.sleep(0)  # so every part is listening before the engine says anything
        hub = discover.Part("hub", lambda _: engine.run(), ())
        tasks.append(asyncio.create_task(_run_part(hub, bus), name=hub.name))
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            bus.close()
            store.close()

    app = FastAPI(lifespan=running, openapi_url=None)
    app.add_middleware(OnlyOurPages, pages=allowed_pages(settings))
    for router in discover.routers():
        app.include_router(router)
    files = Site(site)

    @app.api_route("/{path:path}", methods=["GET", "HEAD"])
    async def site_file(path: str, request: Request) -> Response:
        if path.startswith("api/"):
            raise HTTPException(404)
        return await files.get_response(files.get_path(request.scope), request.scope)

    return app


def serve(settings: HubSettings, parts: Iterable[discover.Part], data: Path | None = None) -> None:
    """Run the program until it's stopped."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app = make_app(settings, parts, data=data)
    store = Store(data)
    store.claim()  # fails here, with a plain message, if another copy has it
    store.close()
    print(f"{brand().product.name} is at http://{ADDRESS}:{settings.port}", flush=True)
    uvicorn.run(
        app,
        host=ADDRESS,
        port=settings.port,
        log_config=None,
        access_log=False,
        ws_max_size=BIGGEST_MESSAGE,
        timeout_graceful_shutdown=5,
    )
