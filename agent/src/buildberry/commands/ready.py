"""Say whether everything is there for a meeting, and how to fix what isn't.

It asks the running program, at its usual address. If that doesn't run, it checks everything else itself. It ends with
an error if something would keep a meeting from working. What's switched off doesn't count, and
`agent/settings/sound.toml` says what that is.
"""

import asyncio

import httpx2
from pydantic import TypeAdapter, ValidationError

from buildberry.contracts.events import ServiceHealth
from buildberry.hub.engine import HubSettings, server_health
from buildberry.hub.server import ADDRESS
from buildberry.settings import SettingsError, load
from buildberry.sound.ready import check, is_ready

WORDS = {"ok": "ok", "slow": "careful", "down": "WRONG", "off": "off"}


def run() -> None:
    try:
        hub = load("hub", HubSettings)
        checks = _ask_the_program(hub) or asyncio.run(check(None, server_health(hub)))
    except SettingsError as problem:
        raise SystemExit(str(problem)) from None
    for one in checks:
        print(f"{WORDS[one.state]:<8} {one.label} [{one.name}]")
        if one.note:
            print(f"{'':<8} {one.note}")
    wrong = sum(one.state == "down" for one in checks)
    if not is_ready(checks):
        raise SystemExit(f"\nNot ready: {wrong} {'thing is' if wrong == 1 else 'things are'} wrong.")
    print("\nReady.")


def _ask_the_program(hub: HubSettings) -> list[ServiceHealth] | None:
    """None if it isn't running, or if something else has its address."""
    try:
        answer = httpx2.get(f"http://{ADDRESS}:{hub.port}/api/ready", timeout=30)
        return TypeAdapter(list[ServiceHealth]).validate_json(answer.content)
    except (httpx2.HTTPError, ValidationError):
        return None
