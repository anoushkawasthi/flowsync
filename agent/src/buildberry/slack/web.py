"""Slack's Web API, for the few methods the agent uses. The tokens are never logged, and never part of an error."""

import asyncio
import json
import logging
import os
from dataclasses import dataclass
from typing import Any

import httpx2
from dotenv import dotenv_values
from pydantic import SecretStr

from ..places import AGENT

log = logging.getLogger(__name__)

API = "https://slack.com/api/"

ENV_FILE = AGENT / ".env"
"""Where the tokens are, if they aren't in the environment. Tests name another file."""

APP_TOKEN = "BUILDBERRY_SLACK_APP_TOKEN"
BOT_TOKEN = "BUILDBERRY_SLACK_BOT_TOKEN"

LONGEST_WAIT = 30.0
"""Seconds. When Slack asks for a longer wait before the next call, the call fails instead."""

SECONDS = 15.0


@dataclass(frozen=True)
class Tokens:
    app: SecretStr
    """`xapp-`: opens the Socket Mode connection."""
    bot: SecretStr
    """`xoxb-`: everything else."""


class TokensWrong(Exception):
    """Only one token, or one that isn't what its name says. The message names what to fix, and never the token."""


def tokens() -> Tokens | None:
    """The two tokens, from the environment or `agent/.env`, or None when neither is set."""
    saved = dotenv_values(ENV_FILE)
    app, bot = (os.environ.get(name) or saved.get(name) or "" for name in (APP_TOKEN, BOT_TOKEN))
    if not app and not bot:
        return None
    for name, value, start in ((APP_TOKEN, app, "xapp-"), (BOT_TOKEN, bot, "xoxb-")):
        if not value:
            raise TokensWrong(f"{name} isn't set. Put both Slack tokens in {ENV_FILE}.")
        if not value.startswith(start):
            raise TokensWrong(f"{name} has to start with {start}. Copy it again from the app's page at Slack.")
    return Tokens(app=SecretStr(app), bot=SecretStr(bot))


class SlackError(Exception):
    """A call that didn't work. The message is Slack's error code, such as `channel_not_found`."""


class Web:
    def __init__(self, tokens: Tokens, http: httpx2.AsyncClient | None = None) -> None:
        self._tokens = tokens
        self._http = http or httpx2.AsyncClient(timeout=SECONDS)

    async def close(self) -> None:
        await self._http.aclose()

    async def call(self, method: str, *, app: bool = False, **values: Any) -> dict[str, Any]:
        """Call one method, with the app's token or the bot's. A wait that Slack asks for is kept, once."""
        token = (self._tokens.app if app else self._tokens.bot).get_secret_value()
        for tried in range(2):
            try:
                response = await self._http.post(
                    API + method, data=_form(values), headers={"Authorization": f"Bearer {token}"}
                )
            except httpx2.HTTPError as error:
                raise SlackError(f"{method} couldn't reach Slack ({type(error).__name__})") from None
            if response.status_code == 429 and tried == 0:
                wait = float(response.headers.get("retry-after", "1"))
                if wait <= LONGEST_WAIT:
                    await asyncio.sleep(wait)
                    continue
            if response.status_code != 200:
                raise SlackError(f"{method} got status {response.status_code}")
            break
        try:
            body: dict[str, Any] = response.json()
        except ValueError:
            raise SlackError(f"{method} got a reply that isn't JSON") from None
        if not body.get("ok"):
            raise SlackError(f"{method}: {body.get('error', 'unknown_error')}")
        return body

    async def thread(self, channel: str, ts: str, most: int) -> list[dict[str, Any]]:
        """The newest `most` messages of a thread, oldest first."""
        messages: list[dict[str, Any]] = []
        cursor = ""
        for _ in range(50):  # 50 pages of 200 is more than any thread that's read
            page = await self.call("conversations.replies", channel=channel, ts=ts, limit=200, cursor=cursor)
            messages = [*messages, *page.get("messages", [])][-most:]
            cursor = page.get("response_metadata", {}).get("next_cursor", "")
            if not page.get("has_more") or not cursor:
                break
        return messages

    async def name_of(self, user: str) -> list[str]:
        """The names a person has in the workspace: the one shown, the real one and the account's."""
        found = (await self.call("users.info", user=user)).get("user", {})
        profile = found.get("profile", {})
        names = (profile.get("display_name"), profile.get("real_name"), found.get("real_name"), found.get("name"))
        return list(dict.fromkeys(name.strip() for name in names if isinstance(name, str) and name.strip()))

    async def post(self, channel: str, thread: str, text: str, blocks: list[dict[str, Any]]) -> str:
        """A message in the thread. Its `ts`, to change it later."""
        body = await self.call("chat.postMessage", channel=channel, thread_ts=thread, text=text, blocks=blocks)
        return str(body["ts"])

    async def update(self, channel: str, ts: str, text: str, blocks: list[dict[str, Any]]) -> None:
        await self.call("chat.update", channel=channel, ts=ts, text=text, blocks=blocks)

    async def tell(self, channel: str, user: str, text: str) -> None:
        """One plain line that only this person sees. It may be missed, so it never fails."""
        try:
            await self.call("chat.postEphemeral", channel=channel, user=user, text=text)
        except SlackError as problem:
            log.warning("A line to one person wasn't sent: %s", problem)

    async def link_to(self, channel: str, ts: str) -> str | None:
        try:
            body = await self.call("chat.getPermalink", channel=channel, message_ts=ts)
        except SlackError as problem:
            log.warning("No link to the thread: %s", problem)
            return None
        link = body.get("permalink")
        return link if isinstance(link, str) else None


def _form(values: dict[str, Any]) -> dict[str, str]:
    """Every method takes a form. Some of those that read take nothing else, and blocks go in it as JSON."""
    return {
        name: value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        for name, value in values.items()
        if value != ""
    }
