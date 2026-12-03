"""A made-up meeting room for `program.py`. It has no browser, and only says how far one would be on its way."""

import asyncio
import os
from typing import get_args

from buildberry.bus import Bus
from buildberry.contracts.inside import MeetingEnded, MeetingStarted
from buildberry.sound.call import caller_of
from buildberry.sound.ready import tell_room
from buildberry.sound.room import BridgeStatus, CallStatus, HandStatus, RoomStatus, WayStep

ENDS = (*(step for step in get_args(WayStep.__value__) if step != "opening"), "no_room")
STEP_SECONDS = 2.5


class Room:
    """The first way into a call ends at `end`. After that it's let in, so *Try again* can be tried."""

    def __init__(self, bus: Bus, end: str) -> None:
        self._bus = bus
        self._caller = caller_of(bus)
        self._end = end
        self._call = CallStatus()

    async def run(self) -> None:
        there = await asyncio.start_server(self._answer, "127.0.0.1", 0)
        os.environ["BUILDBERRY_SOUND_ROOM_PORT"] = str(there.sockets[0].getsockname()[1])
        async with there:
            await asyncio.gather(self._caller.run(), tell_room(self._bus), self._go(there), self._tell())

    async def _tell(self) -> None:
        async for message in self._bus.subscribe(MeetingStarted, MeetingEnded):
            if isinstance(message, MeetingStarted):
                self._caller.meeting_started(message.meeting)
            else:
                self._caller.meeting_ended()
                self._call = CallStatus()

    async def _go(self, there: asyncio.Server) -> None:
        """Take one step after the other, for as long as the program wants this way."""
        while True:
            way = self._caller.state.way
            if way and way.state != "problem" and way.request != self._call.request:
                if self._end == "no_room":
                    there.close()
                self._call = CallStatus(request=way.request, state="opening")
            elif way and self._call.state in ("opening", "asking"):
                await asyncio.sleep(STEP_SECONDS)
                now = self._caller.state.way
                if now and now.request == way.request:
                    self._step(way.call)
            await asyncio.sleep(0.1)

    def _step(self, link: str) -> None:
        early = self._end in ("signed_out", "wrong_link")
        if self._call.state == "opening" and not early:
            self._call.state = "asking"
        elif self._end != "asking":
            self._call.state, self._end = self._end, "in_call"
            self._call.joined = link if self._call.state == "in_call" else None

    async def _answer(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"\r\n\r\n")
        status = RoomStatus(
            chrome=True,
            screen=True,
            bridge=BridgeStatus(program=True, meeting=False, sound=False, problem=""),
            speaker=self._call.joined is not None,
            microphone=self._call.joined is not None,
            quiet_seconds=0,
            hand=HandStatus(button=self._call.joined is not None, works=True),
            call=self._call,
        )
        body = status.model_dump_json().encode()
        writer.write(b"HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: %d\r\n\r\n" % len(body) + body)
        await writer.drain()
        writer.close()
