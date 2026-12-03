"""The connection of a live microphone and speaker. `contracts/sound.py` says what travels on it."""

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, WebSocket

from ...bus import Bus
from ...sound.socket import Connection, line_of
from ..server import bus_of

router = APIRouter()


@router.websocket("/api/sound")
async def sound(socket: WebSocket, bus: Annotated[Bus, Depends(bus_of)]) -> None:
    await socket.accept()
    line, connection = line_of(bus), Connection()
    sending = asyncio.create_task(_send(socket, connection))
    try:
        while (message := await socket.receive())["type"] == "websocket.receive":
            line.read(connection, message.get("text"), message.get("bytes"))
            await asyncio.sleep(0)  # a page that catches up doesn't hold up the others
    finally:
        line.lost(connection)
        sending.cancel()
        await asyncio.gather(sending, return_exceptions=True)


async def _send(socket: WebSocket, connection: Connection) -> None:
    """Send until it's cancelled, until the page is gone, or until the program closes the connection."""
    while (message := await connection.next()) is not None:
        if isinstance(message, bytes):
            await socket.send_bytes(message)
        else:
            await socket.send_text(message)
    await socket.close()
