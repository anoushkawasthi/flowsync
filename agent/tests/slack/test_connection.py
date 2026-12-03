"""The tokens, the connection, and what's kept across a restart."""

import asyncio
import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from buildberry.bus import Bus
from buildberry.contracts.events import ServiceHealth
from buildberry.places import data_folder
from buildberry.slack import part, web
from buildberry.slack.manifest import SCOPES, manifest

from .conftest import APP_TOKEN, BOT_TOKEN, ME, OpenRoom

if TYPE_CHECKING:
    from .conftest import Room


async def _health_of_a_run(env: Path, monkeypatch: pytest.MonkeyPatch) -> list[ServiceHealth]:
    monkeypatch.setattr(web, "ENV_FILE", env)
    bus = Bus()
    with bus.subscribe(ServiceHealth) as said:
        async with asyncio.timeout(5):
            await part.run(bus, connect=_never)
        bus.close()
        return [one async for one in said]


def _never(url: str) -> object:
    raise AssertionError("it connected")


async def test_without_tokens_slack_is_off_and_it_says_so_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    (said,) = await _health_of_a_run(tmp_path / "none.env", monkeypatch)
    assert said.state == "off"
    assert [one.message for one in caplog.records if "Slack" in one.message] == [part.OFF]


SWAPPED = f"BUILDBERRY_SLACK_APP_TOKEN={BOT_TOKEN}\nBUILDBERRY_SLACK_BOT_TOKEN={APP_TOKEN}\n"


@pytest.mark.parametrize(
    ("lines", "named"),
    [
        (f"BUILDBERRY_SLACK_APP_TOKEN={APP_TOKEN}\n", "BUILDBERRY_SLACK_BOT_TOKEN isn't set"),
        (SWAPPED, "has to start with xapp-"),
    ],
    ids=["one token", "swapped"],
)
async def test_a_wrong_token_is_named_and_never_shown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, lines: str, named: str
) -> None:
    (tmp_path / "wrong.env").write_text(lines)
    (said,) = await _health_of_a_run(tmp_path / "wrong.env", monkeypatch)
    assert said.state == "down"
    assert named in said.note
    for text in (said.note, caplog.text):
        assert "made-up" not in text


async def test_a_token_that_slack_refuses_stops_it(open_room: OpenRoom, caplog: pytest.LogCaptureFixture) -> None:
    room = open_room()
    room.slack.refuse["auth.test"] = "invalid_auth"
    await room.until(lambda: room.health())
    await room.quiet()
    assert [one.state for one in room.health()] == ["down"]
    assert room.slack.opened == 0
    assert BOT_TOKEN not in caplog.text and APP_TOKEN not in caplog.text


async def test_each_envelope_is_acknowledged_before_its_handled(room: "Room") -> None:
    room.claude.goes_on.clear()
    room.slack.tag()
    await room.until(lambda: room.claude.read)
    assert len(room.slack.acks) == 1
    assert room.slack.posted and "Reading" in room.slack.last[0]
    room.claude.goes_on.set()
    await room.until(lambda: "Reading" not in room.slack.last[0])


async def test_it_connects_again_at_once_when_slack_asks(room: "Room") -> None:
    room.slack.envelopes.put_nowait({"type": "disconnect", "reason": "refresh_requested"})
    await room.until(lambda: room.slack.opened == 2)
    await room.tagged()


async def test_it_connects_again_after_pauses(open_room: OpenRoom, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING)
    room = open_room()
    room.slack.down = 3
    await room.until(lambda: room.slack.opened == 1)
    pauses = [one.message for one in caplog.records if "Trying again" in one.message]
    assert len(pauses) == 3
    assert [one.state for one in room.health()][-1] == "ok"
    assert "slow" in [one.state for one in room.health()]
    await room.tagged()


async def test_a_draft_is_kept_across_a_restart(open_room: OpenRoom) -> None:
    room = open_room()
    await room.until(lambda: room.slack.opened)
    buttons = await room.tagged()
    await room.stop()
    again = open_room()
    await again.until(lambda: again.slack.opened == 2)
    again.slack.press("final", buttons["final"])
    await again.until(lambda: again.records)
    again.slack.tag()  # the same event, after the restart
    await again.quiet()
    assert len(again.slack.called("chat.postMessage")) == 1


async def test_a_draft_older_than_a_week_is_thrown_away(open_room: OpenRoom) -> None:
    room = open_room()
    await room.until(lambda: room.slack.opened)
    buttons = await room.tagged()
    await room.stop()
    kept = data_folder("slack") / "drafts.json"
    drafts = json.loads(kept.read_text())
    old = (datetime.now(UTC) - timedelta(days=8)).isoformat()
    for draft in drafts["drafts"].values():
        draft["made_at"] = old
    kept.write_text(json.dumps(drafts))
    again = open_room()
    await again.until(lambda: again.slack.opened == 2)
    again.slack.press("final", buttons["final"])
    await again.until(lambda: "thrown away after a week" in again.slack.last[0])
    assert again.records == {}


async def test_its_own_messages_and_tags_are_left_out_of_what_claude_reads(room: "Room") -> None:
    room.slack.messages.append({"ts": "1764763300.000280", "bot_id": "B0", "user": ME, "text": "Reading the thread…"})
    await room.tagged()
    (read,) = room.claude.read
    assert [one["who"] for one in read["thread"]] == ["Riya Sharma", "Kabir", "Riya Sharma"]
    assert read["thread"][0]["text"] == "Sessions: Redis ya Postgres? @Kabir kya bolte ho"
    assert read["asked"] == "save this"
    assert ME not in json.dumps(read)


async def test_only_the_newest_hundred_messages_are_read(room: "Room") -> None:
    many = [{"ts": f"1764763000.{n:06d}", "user": "U0KABIR", "text": f"message {n}"} for n in range(150)]
    room.slack.messages[:0] = many
    await room.tagged()
    (read,) = room.claude.read
    assert len(read["thread"]) == 100
    assert read["thread"][-1]["text"].startswith("Theek hai")


def test_the_manifest_asks_only_for_what_it_needs() -> None:
    app = json.loads(manifest())
    assert app["display_information"]["name"] == app["features"]["bot_user"]["display_name"] != ""
    assert tuple(app["oauth_config"]["scopes"]["bot"]) == SCOPES
    assert app["settings"]["event_subscriptions"]["bot_events"] == ["app_mention"]
    assert app["settings"]["interactivity"]["is_enabled"] is True
    assert app["settings"]["socket_mode_enabled"] is True
