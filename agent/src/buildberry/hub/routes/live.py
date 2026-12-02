"""The live connection of a page that shows the board. `contracts/events.py` says what travels on it."""

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, WebSocket

from ..engine import Engine, Page
from ..server import engine_of

router = APIRouter()


@router.websocket("/api/live")
async def live(socket: WebSocket, engine: Annotated[Engine, Depends(engine_of)]) -> None:
    await socket.accept()
    with engine.join() as page:
        sending = asyncio.create_task(_send(socket, page))
        try:
            while (message := await socket.receive())["type"] == "websocket.receive":
                engine.read(page, message.get("text") or "")
                await asyncio.sleep(0)  # a page that sends a lot at once doesn't hold up the others
        finally:
            sending.cancel()
            await asyncio.gather(sending, return_exceptions=True)


async def _send(socket: WebSocket, page: Page) -> None:
    """Send until it's cancelled, or until the page is gone, which the reading side notices too."""
    while True:
        await socket.send_text(await page.next())
