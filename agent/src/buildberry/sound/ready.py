"""The ready check: what a meeting needs, and how to fix what's missing.

Each check gives one `ServiceHealth`. `down` means a meeting wouldn't work, `slow` that it works less well, and `off`
that it isn't in use. Nothing here costs money: a key is tried with a request that its service answers for free.
"""

import asyncio
import logging
import shutil
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from typing import Any, Literal

import httpx2

from ..brand import brand
from ..bus import Bus
from ..claude.errors import ClaudeError
from ..claude.limit import counter
from ..claude.options import ClaudeSettings
from ..contracts.events import Money, ServerHealth, ServiceHealth, SoundHealth
from ..hearing.choose import before_a_meeting
from ..hub.engine import HubSettings
from ..places import AGENT, SETTINGS, data_folder
from ..publish.publisher import before_start
from ..settings import Service, Settings, SettingsError, key, load
from .room import BridgeStatus, RoomStatus
from .socket import SoundLine

log = logging.getLogger(__name__)

type State = Literal["ok", "slow", "down", "off"]

WAIT_SECONDS = 8.0
MONEY_SECONDS = 10.0
SILENT_SECONDS = 10.0
"""An open microphone that brings no sound for this long is probably switched off."""
ROOM_SECONDS = 2.0
HAND = "Raised hand in Google Meet"
QUIET_CALL_SECONDS = 120.0
"""People in a call are quiet for longer than a microphone is. After this long, something may be wrong."""


class SoundSettings(Settings):
    switched_off: str
    low_disk_mb: int
    room_port: int
    room_page: str

    @property
    def room_address(self) -> str:
        """Where people open the private view."""
        return self.room_page or f"http://localhost:{self.room_port}"


@dataclass(frozen=True)
class _Ask:
    """A request that says whether a key works, and never starts any paid work."""

    label: str
    method: str
    address: str
    header: str
    before: str = ""
    """What stands before the key in the header."""
    more: tuple[tuple[str, str], ...] = ()
    body: dict[str, Any] | None = None


KEYS: dict[Service, _Ask] = {
    "claude": _Ask(
        "Claude key",
        "GET",
        "https://api.anthropic.com/v1/models?limit=1",
        "x-api-key",
        more=(("anthropic-version", "2023-06-01"),),
    ),
    # It has no free address for this. A request with nothing in it is refused, for its key first.
    "sarvam": _Ask("Sarvam key", "POST", "https://api.sarvam.ai/translate", "api-subscription-key", body={}),
    "soniox": _Ask("Soniox key", "GET", "https://api.soniox.com/v1/models", "Authorization", before="Bearer "),
}


def is_ready(checks: Iterable[ServiceHealth]) -> bool:
    return all(check.state != "down" for check in checks)


async def check(
    line: SoundLine | None,
    server: ServerHealth,
    services: Iterable[ServiceHealth] = (),
    http: httpx2.AsyncClient | None = None,
) -> list[ServiceHealth]:
    """Every check, in the order to read them. `line` is None if the program isn't running."""
    hub, settings = load("hub", HubSettings), load("sound", SoundSettings)
    off = set(settings.switched_off.split())
    said = {service.name: service for service in services}
    async with http or httpx2.AsyncClient(timeout=WAIT_SECONDS) as client:
        asked: list[Awaitable[ServiceHealth]] = []
        if "address" not in off:
            asked.append(_address(hub, client))
        asked += [_key(service, ask, client) for service, ask in KEYS.items() if f"{service}-key" not in off]
        answers = {answer.name: answer for answer in await asyncio.gather(*asked)}
        there = await ask_room(settings, client)
    found = [*_sound(line, hub), *room(there, settings)]
    for one in found:
        said.pop(one.name, None)
    found += [answers["address"]] if "address" in answers else []
    found += [answers[f"{service}-key"] for service in KEYS if f"{service}-key" in answers]
    found.append(said.pop("hearing", before_a_meeting()))
    found.append(said.pop("publish", before_start()))
    found.append(await asyncio.to_thread(_money))
    found += said.values()
    found += [*_server(server, hub), _disk(settings)]
    labels = {f"{service}-key": ask.label for service, ask in KEYS.items()} | {"address": "Address"}
    missing = [name for name in labels if name in off]
    found = [one if one.name not in off else _health(one.name, one.label, "off", "") for one in found]
    return found + [_health(name, labels[name], "off", "") for name in missing]


def _health(name: str, label: str, state: State, note: str) -> ServiceHealth:
    return ServiceHealth(name=name, label=label, state=state, note=note)


def _sound(line: SoundLine | None, hub: HubSettings) -> list[ServiceHealth]:
    product = brand().product.name
    if line is None:
        note = f"{product} isn't running. Start it with `uv run buildberry start`, in the folder {AGENT}."
        return [_health("program", product, "down", note), _health("microphone", "Microphone", "off", "")]
    health = line.health()
    return [_microphone(line, health, hub), _connection(line, health)]


def _microphone(line: SoundLine, health: SoundHealth, hub: HubSettings) -> ServiceHealth:
    if line.from_call:
        return _health("microphone", "Microphone, in the call", "ok", "")
    if health.state == "off":
        address = (hub.pages.split() or [f"http://localhost:{hub.port}"])[0]
        note = f"No page has it open. Open {address} on the computer at the table and start a meeting there."
        return _health("microphone", "Microphone", "off", note)
    label = f"Microphone, on {health.microphone or 'a page'}"
    if health.state == "connected" and line.silent_seconds() > SILENT_SECONDS:
        note = "It's open but brings no sound. Switch it on, or pick another one in the computer's sound settings."
        return _health("microphone", label, "down", note)
    return _health("microphone", label, "ok", "")


def _connection(line: SoundLine, health: SoundHealth) -> ServiceHealth:
    match health.state:
        case "reconnecting" if line.from_call:
            note = f"No sound arrives from the call. Start the room again with {room_command('restart')}."
            return _health("connection", "Sound connection", "down", note)
        case "reconnecting":
            note = "No sound arrives. Check the Wi-Fi and Tailscale of that computer, and that the page is still open."
            return _health("connection", "Sound connection", "down", note)
        case "catching_up":
            note = f"It was down and {health.behind / 1000:.0f} seconds of sound are still to come. Wait a moment."
            return _health("connection", "Sound connection", "slow", note)
        case "off":
            return _health("connection", "Sound connection", "off", "It's made when a page opens the microphone.")
    return _health("connection", "Sound connection", "ok", "")


def room_command(do: str) -> str:
    return f"`uv run buildberry room {do}`, in the folder {AGENT}"


async def ask_room(settings: SoundSettings, client: httpx2.AsyncClient) -> RoomStatus | None:
    """How the meeting room is doing. None if it isn't there."""
    try:
        answer = await client.get(f"http://127.0.0.1:{settings.room_port}/health")
        return RoomStatus.model_validate_json(answer.content)
    except (httpx2.HTTPError, ValueError):
        return None


def room(status: RoomStatus | None, settings: SoundSettings) -> list[ServiceHealth]:
    """The room itself, the sound of the call its browser is in, and the agent's hand in that call."""
    label = "Meeting room"
    off = (_health("call", "Sound of the call", "off", ""), _health("meet-hand", HAND, "off", ""))
    if status is None:
        note = f"It isn't running. Only Google Meet needs it: start it with {room_command('start')}."
        return [_health("room", label, "off", note), *off]
    if not status.works or status.bridge is None:
        missing = {"its browser": status.chrome, "its screen": status.screen, "its sound": status.bridge is not None}
        which = " and ".join(name for name, there in missing.items() if not there)
        note = f"It runs without {which}. If that stays, start it again with {room_command('restart')}."
        return [_health("room", label, "down", note), *off]
    if not status.bridge.program:
        note = f"It can't reach {brand().product.name}. Start it again with {room_command('restart')}."
        return [_health("room", label, "down", note), *off]
    call = _call(status, status.bridge, settings)
    return [_health("room", label, "ok", ""), call, _hand(status, settings) if call.state in ("ok", "slow") else off[1]]


def _call(status: RoomStatus, bridge: BridgeStatus, settings: SoundSettings) -> ServiceHealth:
    label = "Sound of the call"
    wrong: State = "down" if bridge.meeting else "off"
    if bridge.problem:
        return _health("call", label, "down", f"The call isn't heard. {bridge.problem}")
    if not status.speaker:
        note = "Its browser isn't in a call. It joins when a meeting is started with the call's link."
        if bridge.meeting:
            note = f"Its browser isn't in the call. Open {settings.room_address} and join the call there."
        return _health("call", label, wrong, note)
    if not status.microphone:
        note = f"The call can't hear {brand().agent.name}. Open {settings.room_address} and allow the microphone there."
        return _health("call", label, wrong, note)
    if status.quiet_seconds > QUIET_CALL_SECONDS:
        note = "Nothing has come from the call for two minutes. If people are talking, "
        note += f"open {settings.room_address} and set the speaker in Meet to the one that begins with Room."
        return _health("call", label, "slow", note)
    return _health("call", label, "ok", "")


def _hand(status: RoomStatus, settings: SoundSettings) -> ServiceHealth:
    """Whether the browser can raise Google Meet's own hand. Without it the meeting works, so it's never `down`."""
    rest = f"{brand().agent.name}'s hand still shows on the board."
    if status.hand is None:
        note = f"The browser's add-on for it doesn't run. {rest} To bring it in, stop the room between two meetings, "
        return _health("meet-hand", HAND, "slow", note + f"then start it with {room_command('start')}.")
    if not status.hand.button:
        note = f"Meet's button for it can't be found. {rest} Open {settings.room_address} and check that the call is "
        note += "joined, that the button is in the bar at the bottom, and that Meet is in English."
        return _health("meet-hand", HAND, "slow", note)
    if not status.hand.works:
        note = f"Meet's button for it was pressed, and nothing changed. {rest} "
        note += f"Open {settings.room_address} to press it there."
        return _health("meet-hand", HAND, "slow", note)
    return _health("meet-hand", HAND, "ok", "")


async def tell_room(bus: Bus) -> None:
    """Publish how the meeting room and its call are doing, at the start and whenever that has changed."""
    told: dict[str, ServiceHealth] = {}
    async with httpx2.AsyncClient(timeout=ROOM_SECONDS) as client:
        while True:
            try:
                settings = load("sound", SoundSettings)
                now = room(await ask_room(settings, client), settings)
            except SettingsError as problem:
                now = [_health("room", "Meeting room", "down", str(problem))]
            for one in now:
                if told.get(one.name) != one:
                    told[one.name] = one
                    bus.publish(one)
            await asyncio.sleep(ROOM_SECONDS)


async def _address(hub: HubSettings, client: httpx2.AsyncClient) -> ServiceHealth:
    """Whether other computers can open the pages, at an address where the browser allows the microphone."""
    pages = hub.pages.split()
    if not pages:
        note = (
            "Only this computer can open the pages. Put https in front with `tailscale serve --bg "
            f"{hub.port}`, and write the address it gives into `pages` in {SETTINGS / 'hub.toml'}."
        )
        return _health("address", "Address", "down", note)
    for page in pages:
        label = f"Address {page}"
        if not page.startswith("https://"):
            note = "Chrome allows the microphone only over https. Use the https address that Tailscale gives."
            return _health("address", label, "down", note)
        try:
            answer = await client.get(page)
        except (httpx2.HTTPError, httpx2.InvalidURL):
            note = "It doesn't answer. Check `tailscale status` and `tailscale serve status` on the server."
            return _health("address", label, "down", note)
        if answer.status_code >= 400:
            note = f"It answers with the error {answer.status_code}. Check that it passes on to port {hub.port}, and "
            note += f"that {brand().product.name} was started again after `pages` was changed."
            return _health("address", label, "down", note)
    return _health("address", f"Address {' and '.join(pages)}", "ok", "")


async def _key(service: Service, ask: _Ask, client: httpx2.AsyncClient) -> ServiceHealth:
    name, variable = f"{service}-key", f"BUILDBERRY_{service.upper()}_KEY"
    try:
        secret = key(service).get_secret_value()
    except SettingsError as problem:
        return _health(name, ask.label, "down", str(problem))
    try:
        headers = {ask.header: ask.before + secret, **dict(ask.more)}
        answer = await client.request(ask.method, ask.address, headers=headers, json=ask.body)
    except (httpx2.HTTPError, ValueError) as problem:
        log.warning("the %s couldn't be tried: %s", ask.label, type(problem).__name__)
        note = "The service can't be reached. Check this server's internet, then try again."
        return _health(name, ask.label, "down", note)
    if answer.status_code in (401, 403):
        note = f"The service refuses it. Make a new one and put it into {AGENT / '.env'} as {variable}=..."
        return _health(name, ask.label, "down", note)
    if answer.status_code == 429:
        note = "The service takes no more requests now. Check that its account has credit left."
        return _health(name, ask.label, "down", note)
    if answer.status_code >= 500:
        note = f"The service has a problem of its own (error {answer.status_code}). Try again in a few minutes."
        return _health(name, ask.label, "down", note)
    return _health(name, ask.label, "ok", "")


def _read_money() -> Money:
    return counter(load("claude", ClaudeSettings)).money()


def _money() -> ServiceHealth:
    try:
        money = _read_money()
    except (SettingsError, ClaudeError) as problem:
        return _health("money", "Claude money", "down", str(problem))
    label = f"Claude money for {money.use.replace('_', ' ')}, ${money.left_usd:.2f} of ${money.limit_usd:g} left"
    if money.state == "used_up":
        note = f"Nothing more is sent to Claude. Only a higher limit in {SETTINGS / 'claude.toml'} changes that."
        return _health("money", label, "down", note)
    if money.state == "nearly_used":
        return _health("money", label, "slow", "It's nearly used up, so keep the meeting short.")
    return _health("money", label, "ok", "")


def _server(server: ServerHealth, hub: HubSettings) -> list[ServiceHealth]:
    rest = "Pause other work on this server, such as builds and tests, and wait a minute."
    busy, full = server.load > hub.busy_load, server.free_memory_mb < hub.busy_memory_mb
    load_label = f"Server load, {server.load:.1f} jobs for each processor thread"
    memory_label = f"Free memory, {server.free_memory_mb / 1000:.1f} GB"
    too_busy = f"Too busy for a meeting: more than {hub.busy_load:g}. {rest}"
    too_full = f"Too little for a meeting: less than {hub.busy_memory_mb / 1000:g} GB. {rest}"
    return [
        _health("load", load_label, "down" if busy else "ok", too_busy if busy else ""),
        _health("memory", memory_label, "down" if full else "ok", too_full if full else ""),
    ]


def _disk(settings: SoundSettings) -> ServiceHealth:
    folder = data_folder()
    free = shutil.disk_usage(folder).free // 1_000_000
    label = f"Free disk space, {free / 1000:.0f} GB"
    if free < settings.low_disk_mb:
        return _health("disk", label, "down", f"A meeting's sound may not fit. Delete what isn't needed near {folder}.")
    return _health("disk", label, "ok", "")


async def tell_money(bus: Bus, read: Callable[[], Money] = _read_money) -> None:
    """Publish how much Claude money is left, at the start and whenever it has changed."""
    told: object = None
    while True:
        try:
            money = await asyncio.to_thread(read)
        except (SettingsError, ClaudeError) as problem:
            if told != str(problem):
                log.warning("can't say how much Claude money is left: %s", problem)
                told = str(problem)
        else:
            if told != money:
                bus.publish(money)
                told = money
        await asyncio.sleep(MONEY_SECONDS)
