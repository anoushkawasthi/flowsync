"""What Claude uses before it replies: the web, and tools of this program. `count_cards` is made up for these tests."""

import asyncio
from pathlib import Path
from typing import Literal

import pytest
from pydantic import BaseModel

from buildberry.claude import Answer, BadReply, CallFailed, Checker, Prompt, Tool, trace
from buildberry.claude.limit import Counter
from buildberry.claude.offline import Replies
from buildberry.claude.options import Tokens
from buildberry.claude.pretend import Reply, Searched, Server

PROMPT = Prompt("test", 1, "Answer.")


class Cards(BaseModel):
    kind: Literal["job", "idea"]


async def count_cards(asked: Cards) -> str:
    return f"3 of the kind {asked.kind}"


COUNT = Tool("count_cards", "How many cards of a kind there are.", Cards, count_cards, seconds=1)


def text(reply: str, checker: Checker) -> str:
    return reply


async def ask(
    server: Server, *tools: Tool[Cards], rounds: int = 2, searches: int = 0, seconds: float = 5
) -> Answer[str]:
    async with server.claude() as claude:
        job = claude.settings.jobs["look_up"]
        job = job.model_copy(update={"rounds": rounds, "searches": searches, "seconds": seconds})
        claude.settings = claude.settings.model_copy(update={"jobs": {"look_up": job}})
        return await claude.ask_with_tools("look_up", PROMPT, "Kitne jobs hain?", tools=tools, check=text)


def wants(**given: object) -> Reply:
    return Reply(("Let me count.",), stop="tool_use", wants=(("count_cards", given),))


def spent() -> float:
    return Counter("building", 50).money().spent_usd


# Tools of ours


async def test_a_tool_is_used_and_claude_gets_what_it_gave(server: Server) -> None:
    server.replies = [wants(kind="job"), Reply(("Teen jobs hain.",))]
    answer = await ask(server, COUNT)
    assert answer.value == "Teen jobs hain.", "what it wrote before isn't part of the reply"
    (used,) = answer.tools
    assert (used.tool, used.input, used.output, used.problem) == (
        "count_cards",
        '{"kind": "job"}',
        "3 of the kind job",
        "",
    )

    first, second = server.asked
    assert all("format" not in request["output_config"] for request in (first, second))
    (offered,) = first["tools"]
    assert offered["name"] == "count_cards"
    assert offered["input_schema"]["properties"]["kind"]["enum"] == ["job", "idea"]
    assert second["messages"][0] == first["messages"][0]
    said, given = second["messages"][1:]
    assert said["role"] == "assistant"
    assert {"type": "tool_use", "id": "toolu_0", "name": "count_cards", "input": {"kind": "job"}} in said["content"]
    assert given["content"] == [{"type": "tool_result", "tool_use_id": "toolu_0", "content": "3 of the kind job"}]


async def test_every_round_is_in_the_traces_and_paid_for(server: Server) -> None:
    server.replies = [wants(kind="job"), Reply(("Teen.",))]
    await ask(server, COUNT)
    first, second = trace.read()
    assert [use.tool for use in first.tools] == ["count_cards"] and second.tools == ()
    assert (first.outcome, second.outcome) == ("ok", "ok")
    assert spent() == pytest.approx(first.usd + second.usd) and first.usd > 0 and second.usd > 0


async def test_a_wrong_input_never_reaches_the_tool(server: Server) -> None:
    server.replies = [wants(kind="song"), wants(kind="idea"), Reply(("Teen.",))]
    answer = await ask(server, COUNT)
    assert answer.value == "Teen."
    wrong, right = answer.tools
    assert "doesn't fit" in wrong.problem and wrong.output == ""
    assert right.output == "3 of the kind idea"
    (result,) = server.asked[1]["messages"][-1]["content"]
    assert result["is_error"] is True and "kind" in result["content"]


async def test_a_tool_that_is_too_slow_or_breaks_doesnt_end_the_call(server: Server) -> None:
    async def sleep(asked: Cards) -> str:
        await asyncio.sleep(10)
        return "never"

    async def broken(asked: Cards) -> str:
        raise OSError("the disk is full")

    for run, problem in ((sleep, "too long"), (broken, "the disk is full")):
        server.replies = [wants(kind="job"), Reply(("Woh abhi nahi dekh paaya.",))]
        answer = await ask(server, Tool("count_cards", "Counts.", Cards, run, seconds=0.05))
        assert answer.value == "Woh abhi nahi dekh paaya."
        assert problem in answer.tools[0].problem


async def test_a_tool_that_doesnt_exist_is_said_to_claude(server: Server) -> None:
    server.replies = [Reply((), stop="tool_use", wants=(("delete_all", {}),)), Reply(("Nahi.",))]
    answer = await ask(server, COUNT)
    assert "no tool" in answer.tools[0].problem


async def test_after_the_last_round_it_has_to_reply(server: Server) -> None:
    server.replies = [wants(kind="job")]
    with pytest.raises(BadReply):
        await ask(server, COUNT, rounds=2)
    assert len(server.asked) == 3
    assert ["tool_choice" in asked for asked in server.asked] == [False, False, True]
    assert server.asked[-1]["tool_choice"] == {"type": "none"}


@pytest.mark.parametrize("rounds", [1, 2])
async def test_a_tool_reply_without_calls_retries_the_same_request(server: Server, rounds: int) -> None:
    server.replies = [wants(kind="job"), Reply(("Let me count again.",), stop="tool_use"), Reply(("Teen.",))]
    answer = await ask(server, COUNT, rounds=rounds)
    assert answer.value == "Teen."
    assert [use.output for use in answer.tools] == ["3 of the kind job"]
    _, before, retried = server.asked
    assert retried == before
    assert [(one.attempt, one.outcome) for one in server.traces] == [(1, "ok"), (1, "failed"), (2, "ok")]


async def test_empty_tool_replies_stop_at_the_attempt_limit(server: Server) -> None:
    server.replies = [Reply((), stop="tool_use")]
    with pytest.raises(CallFailed, match="no tool calls"):
        await ask(server, COUNT, rounds=10)
    assert server.asked == [server.asked[0]] * 3


async def test_the_same_question_to_a_tool_is_only_asked_once(server: Server) -> None:
    ran: list[str] = []

    async def count(asked: Cards) -> str:
        ran.append(asked.kind)
        if asked.kind == "idea":
            raise OSError("the disk is full")
        return "3"

    twice = Reply((), stop="tool_use", wants=(("count_cards", {"kind": "job"}), ("count_cards", {"kind": "job"})))
    server.replies = [twice, wants(kind="idea"), wants(kind="job"), wants(kind="idea"), Reply(("Teen.",))]
    answer = await ask(server, Tool("count_cards", "Counts.", Cards, count, seconds=1), rounds=4)
    assert ran == ["job", "idea"]
    broken = "It went wrong: the disk is full"
    assert [use.output or use.problem for use in answer.tools] == ["3", "3", broken, "3", broken]
    (result,) = server.asked[3]["messages"][-1]["content"]
    assert result["content"] == "3", "Claude still gets a result for each time it asks"


async def test_the_seconds_are_for_all_rounds_together(server: Server) -> None:
    slow = wants(kind="job")
    slow.pause = 0.15
    server.replies = [slow]
    with pytest.raises(CallFailed, match="too long"):
        await ask(server, COUNT, rounds=20, seconds=0.4)
    assert len(server.asked) < 5


# The web


async def test_a_search_of_the_web(server: Server) -> None:
    page = "https://example.com/release"
    server.replies = [Reply(("16.2 aaya hai.",), before="I'll search.", searched=(Searched("db version", (page,)),))]
    answer = await ask(server, searches=2)
    assert answer.value == "16.2 aaya hai."
    (used,) = answer.tools
    assert (used.tool, used.input, used.output, used.problem) == ("web_search", "db version", page, "")
    assert server.asked[0]["tools"] == [{"type": "web_search_20250305", "name": "web_search", "max_uses": 2}]
    assert next(iter(trace.read())).tools == answer.tools


async def test_a_search_is_paid_for(server: Server) -> None:
    server.replies = [Reply(("Haan.",), searched=(Searched("one"), Searched("two")))]
    answer = await ask(server, searches=2)
    async with server.claude() as claude:
        prices = claude.settings.prices
    tokens = prices.models["claude-haiku-5-5"].cost(Tokens(input=100, output=50))
    assert answer.trace.usd == pytest.approx(2 * prices.search.usd + tokens) and answer.trace.usd_is_exact
    assert spent() == pytest.approx(answer.trace.usd)


async def test_what_searches_could_cost_is_set_aside_first(server: Server) -> None:
    async with server.claude() as claude:
        price = claude.settings.prices.search.usd
    during: list[float] = []
    server.on_asked = lambda: during.append(spent())
    await ask(server, searches=2)
    assert during[0] > 2 * price > spent()


async def test_a_search_that_failed_says_so_and_is_free(server: Server) -> None:
    server.replies = [Reply(("Hmm.",), searched=(Searched("one", error="unavailable"), Searched("two", pages=())))]
    failed, empty = (await ask(server, searches=2)).tools
    assert (failed.problem, failed.output) == ("unavailable", "")
    assert (empty.problem, empty.output) == ("no pages", "")


async def test_a_search_that_takes_too_long_is_stopped_and_counted_in_full(server: Server) -> None:
    server.replies = [Reply(("Late.",), searched=(Searched("one", seconds=5),))]
    with pytest.raises(CallFailed, match="too long"):
        await ask(server, searches=1, seconds=0.2)
    (written,) = trace.read()
    assert written.outcome == "failed" and not written.usd_is_exact and written.usd > 0.01


async def test_other_calls_get_no_tools(server: Server) -> None:
    async with server.claude() as claude, claude.stream("answer", PROMPT, "?", check=text) as stream:
        async for _ in stream:
            pass
    assert "tools" not in server.asked[0]


async def test_a_saved_reply_remembers_what_was_used(server: Server, tmp_path: Path) -> None:
    replies = Replies(tmp_path / "replies")
    server.replies = [wants(kind="job"), Reply(("Teen.",))]
    claude = server.claude()
    claude._save, claude._replies = True, replies
    job = claude.settings.jobs["look_up"].model_copy(update={"rounds": 1, "searches": 0})
    claude.settings = claude.settings.model_copy(update={"jobs": {"look_up": job}})
    async with claude:
        real = await claude.ask_with_tools("look_up", PROMPT, "Kitne?", tools=[COUNT], check=text)
    offline = server.claude(offline=True)
    offline._replies = replies
    async with offline:
        saved = await offline.ask_with_tools("look_up", PROMPT, "Kitne?", tools=[COUNT], check=text)
    assert (saved.value, saved.tools) == (real.value, real.tools)
    assert len(server.asked) == 2
