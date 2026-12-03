"""The Slack app's manifest: the rights it needs, its one event, and its name from `contracts/brand.json`."""

import json
from pathlib import Path

from ..brand import brand

SCOPES = ("app_mentions:read", "channels:history", "groups:history", "chat:write", "users:read")


def manifest() -> str:
    app = json.loads(Path(__file__).with_name("manifest.json").read_text(encoding="utf-8"))
    name = brand().agent.name
    app["display_information"]["name"] = name
    app["features"]["bot_user"]["display_name"] = name
    return json.dumps(app, indent=2)
