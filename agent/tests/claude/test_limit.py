import asyncio
import logging
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import BaseModel

from buildberry.claude import Checker, ClaudeError, LimitReached, Prompt
from buildberry.claude.limit import Counter, Teller, counter
from buildberry.claude.options import ClaudeSettings, Tokens
from buildberry.claude.pretend import Reply, Server
from buildberry.settings import SettingsError, load

PROMPT = Prompt("test", 1, "Answer.")


class Word(BaseModel):
    word: str


def word(reply: Word, checker: Checker) -> str:
    return reply.word


async def ask(server: Server, **changes: object) -> str:
    async with server.claude(**changes) as claude:
        return (await claude.ask("judge", PROMPT, "data", reply=Word, check=word)).value


async def most_usd(server: Server) -> float:
    """What such a call sets aside."""
    await ask(server)
    with sqlite3.connect(counter(load("claude", ClaudeSettings)).path) as db:
        (reserved,) = db.execute("SELECT reserved_usd FROM calls").fetchone()
        db.execute("DELETE FROM calls")
    server.asked.clear()
    return float(reserved)


def test_the_limits_are_the_agreed_ones() -> None:
    settings = load("claude", ClaudeSettings)
    assert settings.use == "building"
    assert [settings.limit_usd(use) for use in ("building", "live", "pull_requests")] == [50, 25, 10]


async def test_a_call_is_counted_at_its_real_cost(server: Server) -> None:
    server.replies = [Reply(input=1000, cache_write=2000, cache_read=3000, output=400)]
    await ask(server)
    money = counter(load("claude", ClaudeSettings)).money()
    assert money.spent_usd == pytest.approx((1000 * 2 + 2000 * 2.5 + 3000 * 0.1 + 400 * 10) / 1e6)
    assert money.left_usd == pytest.approx(50 - money.spent_usd)


def test_haiku_costs_more_when_the_prompt_is_long() -> None:
    haiku = load("claude", ClaudeSettings).prices.models["claude-haiku-5-5"]
    assert haiku.cost(Tokens(input=60_000, cache_read=40_000, output=1000)) == pytest.approx(0.0069)
    assert haiku.cost(Tokens(input=60_001, cache_read=40_000, output=1000)) == pytest.approx(0.0345005)


async def test_what_is_set_aside_is_never_less_than_the_cost(server: Server) -> None:
    """With every byte of the request a token of its own, all of it written to the cache, and the longest reply."""
    most = await most_usd(server)
    server.replies = [Reply(cache_write=1500, input=0, output=6000)]
    await ask(server)
    assert counter(load("claude", ClaudeSettings)).money().spent_usd <= most


async def test_a_call_that_could_pass_the_limit_isnt_sent(server: Server) -> None:
    most = await most_usd(server)
    with pytest.raises(LimitReached, match="building"):
        await ask(server, limit_building_usd=most - 0.000001)
    assert server.asked == []
    assert server.traces[-1].outcome == "over_limit"
    await ask(server, limit_building_usd=most)
    assert len(server.asked) == 1


async def test_two_calls_at_the_same_moment_cant_pass_the_limit_together(server: Server) -> None:
    most = await most_usd(server)
    server.replies = [Reply(pause=0.05)]
    calls = (ask(server, limit_building_usd=1.9 * most) for _ in range(5))
    results = await asyncio.gather(*calls, return_exceptions=True)
    assert len(server.asked) == 1
    assert sorted(map(str, results))[-1] == "haan"
    assert sum(isinstance(result, LimitReached) for result in results) == 4


def another_program(limit: float, then: str) -> subprocess.Popen[str]:
    """A second program that spends from the same counter. It's ready, and calls when it gets a line."""
    command = [sys.executable, str(Path(__file__).with_name("another_program.py")), str(limit), then]
    program = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    assert program.stdout is not None and program.stdout.readline() == "ready\n"
    return program


async def test_two_processes_at_the_same_moment_cant_pass_the_limit_together(server: Server, data: Path) -> None:
    most = await most_usd(server)
    for _ in range(3):
        programs = [another_program(1.9 * most, "answer") for _ in range(2)]
        for program in programs:
            assert program.stdin is not None
            program.stdin.write("now\n")
            program.stdin.flush()
        assert sorted(program.communicate(timeout=60)[0] for program in programs) == ["0\n", "1\n"]
        (data / "money" / "building.db").unlink()


async def test_a_program_that_dies_after_sending_has_spent_the_most(server: Server) -> None:
    most = await most_usd(server)
    program = another_program(50, "die")
    program.communicate("now\n", timeout=60)
    assert program.returncode == 9
    assert counter(load("claude", ClaudeSettings)).money().spent_usd == most


async def test_each_use_has_its_own_counter(server: Server, data: Path) -> None:
    await ask(server, use="building")
    settings = load("claude", ClaudeSettings)
    assert counter(settings).money().spent_usd > 0
    assert counter(settings, "live").money().spent_usd == 0
    with pytest.raises(LimitReached):
        await ask(server, use="building", limit_building_usd=0)
    await ask(server, use="live", limit_building_usd=0)
    assert {path.name for path in (data / "money").iterdir()} == {"building.db", "live.db"}


@pytest.mark.parametrize(
    ("spent", "state"),
    [(0, "ok"), (4.99, "ok"), (5, "half_used"), (7.99, "half_used"), (8, "nearly_used"), (9.995, "used_up")],
)
def test_the_states(spent: float, state: str) -> None:
    money = Counter("live", 10)
    money.settle(money.reserve("judge", "claude-sonnet-5-5", spent), spent)
    assert money.money().state == state
    if state == "used_up":
        with pytest.raises(LimitReached):
            money.reserve("judge", "claude-haiku-5-5", 0.0001)


def test_people_are_told_once_at_half_and_once_at_80_percent(caplog: pytest.LogCaptureFixture) -> None:
    teller, money = Teller(), Counter("building", 10)
    with caplog.at_level(logging.WARNING):
        for spent in (1, 4, 1, 1, 1, 1, 0.5, 0.496):
            money.reserve("judge", "claude-sonnet-5-5", spent)
            teller.look(money.money())
    told = [record.getMessage() for record in caplog.records]
    assert [line.partition(" is spent")[0][-11:] for line in told] == ["5.00 of $10", "8.00 of $10", "0.00 of $10"]


async def test_from_80_percent_of_live_haiku_does_every_job(server: Server) -> None:
    live = Counter("live", 25)
    live.reserve("judge", "claude-sonnet-5-5", 19.9)
    await ask(server, use="live")
    assert server.asked[-1]["model"] == "claude-sonnet-5-5"
    live.reserve("judge", "claude-sonnet-5-5", 0.1)
    async with server.claude(use="live") as claude:
        for job in claude.settings.jobs:
            await claude.ask(job, PROMPT, "data", reply=Word, check=word)
            assert server.asked[-1]["model"] == "claude-haiku-5-5"
            assert server.traces[-1].asked_model == "claude-haiku-5-5"


async def test_building_keeps_its_models_at_80_percent(server: Server) -> None:
    Counter("building", 50).reserve("judge", "claude-sonnet-5-5", 45)
    await ask(server)
    assert server.asked[-1]["model"] == "claude-sonnet-5-5"


async def test_a_counter_that_cant_be_read_stops_every_call(server: Server, data: Path) -> None:
    (data / "money").mkdir(parents=True)
    (data / "money" / "building.db").write_text("not a counter " * 100)
    with pytest.raises(ClaudeError, match=r"building\.db"):
        await ask(server)
    assert server.asked == []


def test_a_model_without_a_price_cant_be_used(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUILDBERRY_CLAUDE_SAVING_MODEL", "claude-unheard-of")
    with pytest.raises(SettingsError, match="no price for claude-unheard-of"):
        load("claude", ClaudeSettings)
