"""Brings the agent into a Google Meet call, and starts the meeting once it's in.

The agent's browser runs in the meeting room (`deploy/meet/`). What's here only says which call is wanted: the room
asks for that at `/api/call`, opens the call and presses Meet's button, and says at its `/health` how far it is. So a
wish that is over is never carried out later, whatever happens to either side in between.

`contracts/call.py` says what a page sends and reads.
"""

import asyncio
import logging
import time
from contextlib import suppress
from pathlib import Path
from weakref import WeakKeyDictionary

import httpx2
from pydantic import ValidationError

from ..brand import brand
from ..bus import Bus
from ..contracts.call import BringIn, CallLink, CallMeeting, CallProblem, CallState, OnTheWay
from ..contracts.events import Meeting, StartMeeting
from ..places import data_folder
from ..settings import load
from .ready import ROOM_SECONDS, SoundSettings, ask_room, room_command
from .room import RoomStatus, WayStep, write

log = logging.getLogger(__name__)

LOOK_SECONDS = 0.5
GONE_SECONDS = 3.0
"""After this long without its room, the agent isn't coming."""
SILENT_SECONDS = 20.0
"""The room is there, but its browser has said nothing about the call for this long."""
OPENING_SECONDS = 60.0
"""A call is open long before this. Its page shows something that the browser's add-on doesn't know."""
START_SECONDS = 5.0


class NotNow(Exception):
    """This call can't be joined now. It says why in plain words."""


def what_to_do(problem: CallProblem) -> tuple[str, str]:
    """What went wrong in one plain line, and what helps."""
    agent = brand().agent.name
    match problem:
        case "no_room":
            return "The meeting room isn’t running.", f"Start it with {room_command('start')}, then try again."
        case "no_browser":
            return (
                f"{agent}’s browser doesn’t answer.",
                f"Stop the room with {room_command('stop')}, start it with {room_command('start')}, then try again.",
            )
        case "signed_out":
            return f"{agent}’s browser isn’t signed in to Google.", "Open it, sign in there, then try again."
        case "refused":
            return f"The host said no to {agent}.", f"Ask them to let {agent} in, then try again."
        case "not_let_in":
            return f"Nobody let {agent} in.", "Try again, and press Admit when Meet asks you in your call."
        case "wrong_link":
            return "Meet doesn’t know this call.", "Copy the link from your call and try again."
        case "no_way_in":
            return f"{agent} can’t find the button to join.", f"Open {agent}’s browser and join the call there."
        case "other_meeting":
            return "Another meeting began.", "Only one can be on at a time. End it first, then try again."
        case "not_started":
            return f"{agent} is in your call, but the meeting didn’t start.", "Try again."


class Caller:
    """The one call that the agent is wanted in, and the call of the meeting that's on."""

    def __init__(self, bus: Bus) -> None:
        self._bus = bus
        self._wish: BringIn | None = None
        self._way: OnTheWay | None = None
        self._meeting: Meeting | None = None
        self._on: CallMeeting | None = None
        self._asked = asyncio.Event()
        self._finding: asyncio.Task[None] | None = None

    @property
    def state(self) -> CallState:
        return CallState(way=self._way, on=self._on)

    def bring(self, wish: BringIn) -> None:
        """Start on the way there, unless the agent is in that call's meeting or on its way already."""
        agent = brand().agent.name
        if self._on and self._on.call == wish.call:
            return
        if self._meeting:
            raise NotNow("Another meeting is on. Only one can be on at a time.")
        if self._way and self._way.state != "problem":
            if self._way.call != wish.call:
                raise NotNow(f"{agent} is on its way into another call.")
            return
        self._wish = wish
        self._way = OnTheWay(request=wish.request, call=wish.call, state="opening", problem=None, said="", do="")
        self._asked.set()

    def stop(self, request: str) -> None:
        """Don't go on with this one. The room then takes its browser back, if it isn't in the call yet."""
        if self._way and self._way.request == request:
            self._wish = self._way = None

    def meeting_started(self, meeting: Meeting) -> None:
        self._meeting = meeting
        way, self._on = self._way, None
        if way and way.state == "in_call" and meeting.mode == "meet":
            self._remember(meeting, way.call)
            self._wish = self._way = None
            return
        if way and way.state != "problem":
            self._fail("other_meeting")
        if meeting.mode == "meet" and not self._recall(meeting):
            self._finding = asyncio.create_task(self._find(meeting))

    def meeting_ended(self) -> None:
        self._meeting = self._on = None
        _file().unlink(missing_ok=True)

    async def run(self) -> None:
        """Follow the room while the agent is on its way somewhere, until it's cancelled."""
        async with httpx2.AsyncClient(timeout=ROOM_SECONDS) as client:
            while True:
                await self._asked.wait()
                self._asked.clear()
                if self._wish:
                    try:
                        await self._follow(self._wish, client)
                    except Exception:
                        log.exception("following the agent into the call went wrong")
                        if self._wish:
                            self._fail("no_browser")

    async def _follow(self, wish: BringIn, client: httpx2.AsyncClient) -> None:
        began = there = heard = time.monotonic()
        while True:
            status = await ask_room(load("sound", SoundSettings), client)
            if self._wish is not wish:
                return
            now = time.monotonic()
            if status and status.works:
                there = now
            if status and status.call and status.call.request == wish.request and status.call.state:
                heard = now
                if not self._hear(status.call.state):
                    return
            if now - there > GONE_SECONDS:
                return self._fail("no_browser" if status else "no_room")
            if now - heard > SILENT_SECONDS:
                return self._fail("no_browser")
            assert self._way
            if self._way.state == "in_call":
                return await self._start(wish)
            if self._way.state == "opening" and now - began > OPENING_SECONDS:
                return self._fail("no_way_in")
            await asyncio.sleep(LOOK_SECONDS)

    def _hear(self, state: WayStep) -> bool:
        """Take what the browser says. False if it isn't going on."""
        assert self._way
        match state:
            case "opening" | "asking" | "in_call":
                self._way = self._way.model_copy(update={"state": state})
                return True
            case _:
                self._fail(state)
                return False

    async def _start(self, wish: BringIn) -> None:
        """The agent is in the call, so the meeting starts. `meeting_started` hears about it."""
        self._bus.publish(
            StartMeeting(
                request=wish.request,
                mode="meet",
                title=wish.title,
                people=wish.people,
                words=wish.words,
                everyone_agreed=wish.everyone_agreed,
            )
        )
        until = time.monotonic() + START_SECONDS
        while self._wish is wish:
            if time.monotonic() > until:
                return self._fail("not_started")
            await asyncio.sleep(LOOK_SECONDS / 5)

    def _fail(self, problem: CallProblem) -> None:
        if self._way:
            said, do = what_to_do(problem)
            # Made anew, because a copy isn't checked.
            way = {"state": "problem", "problem": problem, "said": said, "do": do}
            self._way = OnTheWay.model_validate(self._way.model_dump() | way)
        self._wish = None

    async def _find(self, meeting: Meeting) -> None:
        """Somebody joined the call by hand. Its link is known only if the browser can say it."""
        async with httpx2.AsyncClient(timeout=ROOM_SECONDS) as client:
            status: RoomStatus | None = await ask_room(load("sound", SoundSettings), client)
        if self._meeting is meeting and status and status.call and status.call.joined:
            with suppress(ValidationError):
                self._remember(meeting, status.call.joined)

    def _remember(self, meeting: Meeting, call: CallLink) -> None:
        self._on = CallMeeting(meeting=meeting.id, call=call)
        write(_file(), self._on)

    def _recall(self, meeting: Meeting) -> bool:
        """After the program was started again in the middle of a meeting, its call is in a file."""
        with suppress(OSError, ValidationError):
            kept = CallMeeting.model_validate_json(_file().read_bytes())
            if kept.meeting == meeting.id:
                self._on = kept
        return self._on is not None


def _file() -> Path:
    """Where the call of the meeting that's on is kept, for as long as it's on."""
    return data_folder() / "call.json"


_CALLERS: WeakKeyDictionary[Bus, Caller] = WeakKeyDictionary()


def caller_of(bus: Bus) -> Caller:
    """What brings the agent into calls, in the program that has this bus."""
    if bus not in _CALLERS:
        _CALLERS[bus] = Caller(bus)
    return _CALLERS[bus]
