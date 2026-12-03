import json
from typing import Any

import pytest
from pydantic import TypeAdapter

from buildberry.claude import LimitReached
from buildberry.claude.pretend import Reply, Server
from buildberry.contracts.pr_check import PullRequestCheck
from buildberry.judge import judge_change, judge_statement
from buildberry.judge.cases import decisions
from buildberry.places import CONTRACTS

SAID = "Login sessions Redis mein daal dete hain."
SPOKEN = {
    "decision": "decision-sessions-in-postgres",
    "decision_words": "Login sessions are kept in a Postgres table.",
    "said_words": "Redis mein daal dete hain",
    "reason": "Redis was turned down.",
    "sure": True,
}
CODE = {
    "decision": "decision-poll-for-orders",
    "decision_words": "WebSocket",
    "file": "web/orders/updates.ts",
    "line": 4,
    "code_words": "new WebSocket(`/orders/${id}/live`)",
    "reason": "WebSocket was turned down.",
    "sure": True,
}


def server(*against: dict[str, Any]) -> Server:
    return Server([Reply((json.dumps({"against": against}),))])


def sample() -> PullRequestCheck:
    pairs = json.loads((CONTRACTS / "samples" / "pull-requests.json").read_text(encoding="utf-8"))
    return TypeAdapter(PullRequestCheck).validate_python(pairs[0]["input"])


async def test_a_statement_that_goes_against_a_decision() -> None:
    async with server(SPOKEN).claude() as claude:
        result = await judge_statement(claude, SAID, decisions())
    assert result.verdict == "conflict"
    (conflict,) = result.conflicts
    assert conflict.decision_words == SPOKEN["decision_words"] and conflict.said_words == SPOKEN["said_words"]


@pytest.mark.parametrize(
    "change",
    [
        {"sure": False},
        {"decision": "decision-made-up"},
        {"decision": "decision-move-to-vite", "decision_words": "The front end moves to Vite."},  # only an idea
        {"decision_words": "Never use Redis"},
        {"said_words": "Redis le lete hain"},
        {"said_words": "Session table"},  # from the line before
    ],
)
async def test_without_both_real_quotes_it_isnt_a_conflict(change: dict[str, Any]) -> None:
    async with server(SPOKEN | change).claude() as claude:
        result = await judge_statement(claude, SAID, decisions(), before=["Session table slow hai."])
    assert (result.verdict, result.conflicts) == ("not_sure", ())
    only_unsure = change == {"sure": False}
    assert [one.decision for one in result.unsure] == ([SPOKEN["decision"]] if only_unsure else [])


async def test_every_final_decision_is_sent_and_no_other() -> None:
    claude_server = server()
    async with claude_server.claude() as claude:
        assert (await judge_statement(claude, SAID, reversed(decisions()))).verdict == "fine"
    stable, data = claude_server.asked[0]["messages"][0]["content"]
    sent = [decision["id"] for decision in json.loads(stable["text"])["decisions"]]
    assert sent == sorted(decision.id for decision in decisions() if decision.status == "final")
    assert json.loads(data["text"]) == {"before": [], "said": SAID}
    assert SAID not in str(claude_server.asked[0]["system"])


async def test_a_change_that_goes_against_a_decision() -> None:
    async with server(CODE).claude() as claude:
        result = await judge_change(claude, sample())
    assert result.verdict == "conflict"
    assert (result.conflicts[0].line, result.conflicts[0].code_words) == (4, CODE["code_words"])


@pytest.mark.parametrize(
    "change",
    [
        {"line": 5},
        {"line": 3, "code_words": "export function watchOrder"},  # not a changed line
        {"file": "web/orders/other.ts"},
        {"decision": "decision-photos-on-disk", "decision_words": "Dish photos"},  # replaced
    ],
)
async def test_a_conflict_has_to_point_to_a_changed_line(change: dict[str, Any]) -> None:
    async with server(CODE | change).claude() as claude:
        result = await judge_change(claude, sample())
    assert (result.verdict, result.conflicts) == ("not_sure", ())


async def test_an_unusable_reply_means_not_sure() -> None:
    async with Server([Reply(("{",))]).claude() as claude:
        assert (await judge_statement(claude, SAID, decisions())).verdict == "not_sure"
        assert (await judge_change(claude, sample())).verdict == "not_sure"


async def test_no_money_is_said_and_never_taken_for_an_answer() -> None:
    async with server().claude(limit_building_usd=0) as claude:
        with pytest.raises(LimitReached):
            await judge_statement(claude, SAID, decisions())


async def test_nothing_is_sent_when_there_is_nothing_to_compare() -> None:
    claude_server = server()
    unsettled = [decision for decision in decisions() if decision.status != "final"]
    picture = sample().files[1]
    async with claude_server.claude() as claude:
        assert (await judge_statement(claude, SAID, unsettled)).verdict == "fine"
        assert (await judge_change(claude, sample().model_copy(update={"files": (picture,)}))).verdict == "not_sure"
    assert claude_server.asked == []


def asked_models(claude_server: Server) -> list[str]:
    return [asked["model"] for asked in claude_server.asked]


async def test_an_empty_first_look_asks_nothing_more() -> None:
    claude_server = server()
    async with claude_server.claude() as claude:
        assert (await judge_change(claude, sample())).verdict == "fine"
    assert asked_models(claude_server) == ["claude-haiku-5-5"]


@pytest.mark.parametrize(
    "first",
    [
        json.dumps({"against": [CODE]}),
        json.dumps({"against": [CODE | {"sure": False}]}),
        json.dumps({"against": [CODE | {"code_words": "not there"}]}),
        "{",
    ],
    ids=["listed", "unsure", "wrong quote", "broken"],
)
async def test_anything_but_an_empty_first_look_goes_on_to_the_judge(first: str) -> None:
    claude_server = Server([Reply((first,)), Reply((json.dumps({"against": []}),))])
    async with claude_server.claude() as claude:
        assert (await judge_change(claude, sample())).verdict == "fine"  # the second reply counts alone
    assert asked_models(claude_server) == ["claude-haiku-5-5", "claude-sonnet-5-5"]
    looked, judged = claude_server.asked
    assert looked["messages"] == judged["messages"] and looked["system"] == judged["system"]
