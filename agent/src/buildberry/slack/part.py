"""The agent in Slack, as a part of the running program. Without the two tokens it says so once, and stops."""

import asyncio
import logging
from collections.abc import Callable
from contextlib import closing

import httpx2

from ..bus import Bus, Subscription
from ..claude import Claude
from ..contracts.events import ServiceHealth
from ..contracts.inside import RecordSaved
from ..hub.engine import HubSettings
from ..hub.server import ADDRESS
from ..hub.store import Store
from ..settings import SettingsError, load
from .drafts import Drafts
from .socket import PAUSES, Connect, connect, listen
from .web import SlackError, Tokens, TokensWrong, Web, tokens
from .work import SlackSettings, Work

log = logging.getLogger(__name__)

OFF = "Slack isn't set up. To set it up, see agent/src/buildberry/slack/__init__.py."
WRONG_TOKEN = "Slack refused the bot token. Copy it again from the app's page at Slack, into agent/.env."
REFUSED = ("invalid_auth", "not_authed", "account_inactive", "token_revoked")
"""Slack's codes for a token that won't work, however often it's tried."""
TIDY_SECONDS = 3600.0
"""How often drafts older than a week are thrown away."""


def health(state: str, note: str = "") -> ServiceHealth:
    """Slack being away is `slow`, as `down` is for what keeps a meeting from working."""
    return ServiceHealth.model_validate({"name": "slack", "label": "Slack", "state": state, "note": note})


async def run(
    bus: Bus,
    make_claude: Callable[[], Claude] = Claude,
    *,
    http: httpx2.AsyncClient | None = None,
    connect: Connect = connect,
    pauses: tuple[float, ...] = PAUSES,
) -> None:
    """`http` and `connect` take the place of Slack in tests."""
    with bus.subscribe(RecordSaved) as saved:
        try:
            found = tokens()
            settings = load("slack", SlackSettings)
        except (TokensWrong, SettingsError) as problem:
            log.warning("%s", problem)
            bus.publish(health("down", str(problem)))
            return
        if found is None:
            log.info(OFF)
            bus.publish(health("off", OFF))
            return
        await _serve(bus, make_claude, found, settings, http, connect, pauses, saved)


async def _serve(
    bus: Bus,
    make_claude: Callable[[], Claude],
    found: Tokens,
    settings: SlackSettings,
    http: httpx2.AsyncClient | None,
    connect: Connect,
    pauses: tuple[float, ...],
    saved: Subscription[RecordSaved],
) -> None:
    web = Web(found, http)
    try:
        me = await _who_am_i(web, bus, pauses)
        if me is None:
            return
        with closing(Store()) as store:
            records = store.records()
        address = (settings.address or _site(load("hub", HubSettings))).rstrip("/")
        async with make_claude() as claude, asyncio.TaskGroup() as group:
            work = Work(bus, web, claude, settings, address, records, Drafts(), me)
            work.throw_away_old()

            def on_state(connected: bool) -> None:
                bus.publish(health("ok") if connected else health("slow", "Slack can't be reached. Trying again."))

            listening = group.create_task(listen(web, work.handle, on_state=on_state, connect=connect, pauses=pauses))
            tidying = group.create_task(_tidy(work))
            async for message in saved:
                work.take(message)
            listening.cancel()
            tidying.cancel()
    finally:
        await web.close()


async def _who_am_i(web: Web, bus: Bus, pauses: tuple[float, ...]) -> str | None:
    """The agent's own user ID, or None when the token is refused."""
    failed = 0
    while True:
        try:
            return str((await web.call("auth.test"))["user_id"])
        except SlackError as problem:
            if any(
                code in str(problem) for code in ("invalid_auth", "not_authed", "account_inactive", "token_revoked")
            ):
                log.warning(WRONG_TOKEN)
                bus.publish(health("down", WRONG_TOKEN))
                return None
            bus.publish(health("slow", "Slack can't be reached. Trying again."))
            await asyncio.sleep(pauses[min(failed, len(pauses) - 1)])
            failed += 1


async def _tidy(work: Work) -> None:
    while True:
        await asyncio.sleep(TIDY_SECONDS)
        work.throw_away_old()


def _site(hub: HubSettings) -> str:
    return next(iter(hub.pages.split()), f"http://{ADDRESS}:{hub.port}")
