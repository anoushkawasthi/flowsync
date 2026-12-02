"""Run the program: the live board, the saved meetings and the site."""

from buildberry import discover
from buildberry.hub.engine import HubSettings
from buildberry.hub.server import serve
from buildberry.hub.store import StoreInUse
from buildberry.settings import SettingsError, load


def run() -> None:
    try:
        serve(load("hub", HubSettings), discover.parts())
    except (SettingsError, StoreInUse) as problem:
        raise SystemExit(str(problem)) from None
