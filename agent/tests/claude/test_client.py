import json
import logging
from datetime import UTC, datetime
from pathlib import Path

import httpx2
import pytest
from pydantic import BaseModel

from buildberry.brand import brand
from buildberry.claude import BadReply, CallFailed, Checker, ClaudeError, NoSavedReply, Prompt, trace
from buildberry.claude.limit import Counter
from buildberry.claude.offline import Replies, SavedReply, key
from buildberry.claude.options import Tokens
from buildberry.claude.pretend import Reply, Server

PROMPT = Prompt("test", 3, "Answer.")


class Word(BaseModel):
    word: str
    record: str = "decision-a"


def word(reply: Word, checker: Checker) -> str | None:
    return reply.word if checker.known(reply.record, {"decision-a"}) else None


def text(reply: str, checker: Checker) -> str:
    return reply


def spent() -> float:
    return Counter("building", 50).money().spent_usd


async def ask(server: Server) -> str | None:
    async with server.claude() as claude:
        return (await claude.ask("judge", PROMPT, "said", stable="records", reply=Word, check=word)).value


async def test_what_is_sent(server: Server) -> None:
    assert await ask(server) == "haan"
    (asked,) = server.asked
    assert asked["model"] == "claude-sonnet-5-5"
    assert asked["system"] == [{"type": "text", "text": "Answer.", "cache_control": {"type": "ephemeral"}}]
    assert asked["messages"] == [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "records", "cache_control": {"type": "ephemeral"}},
                {"type": "text", "text": "said"},
            ],
        }
    ]
    assert asked["output_config"]["effort"] == "medium"
    assert asked["output_config"]["format"]["schema"]["additionalProperties"] is False
    assert server.headers[0]["x-api-key"] == "sk-made-up-key"
    assert "thinking" not in asked, "Claude decides how much it thinks"


async def test_a_job_can_do_without_thinking(server: Server) -> None:
    async with server.claude() as claude:
        await claude.ask("notes", PROMPT, "said", reply=Word, check=word)
    assert server.asked[0]["thinking"] == {"type": "disabled"}


async def test_every_call_writes_a_trace(server: Server, data: Path) -> None:
    server.replies = [Reply(('{"word":', ' "haan"}'), model="claude-sonnet-5-5-really", input=10, output=20)]
    await ask(server)
    (written,) = trace.read()
    assert written == server.traces[0]
    assert (written.job, written.prompt, written.attempt) == ("judge", "test/v3", 1)
    assert (written.asked_model, written.model) == ("claude-sonnet-5-5", "claude-sonnet-5-5-really")
    assert (written.stable, written.data, written.output) == ("records", "said", '{"word": "haan"}')
    assert (written.outcome, written.dropped, written.request) == ("ok", (), "req_1")
    assert (written.tokens.input, written.tokens.output) == (10, 20)
    assert written.first_ms is not None and 0 <= written.first_ms <= written.ms
    assert written.usd == spent() > 0
    file = data / "traces" / f"{datetime.now(UTC).date()}.jsonl"
    assert file.stat().st_mode & 0o077 == 0


def all_files(folder: Path) -> bytes:
    return b"".join(path.read_bytes() for path in folder.rglob("*") if path.is_file())


async def test_the_key_is_never_written(server: Server, data: Path) -> None:
    server.replies = [Reply(('{"word": "sk-made-up-key"}',))]
    assert await ask(server) == "sk-made-up-key"
    assert b"[hidden]" in all_files(data) and b"sk-made-up-key" not in all_files(data)


@pytest.mark.parametrize(
    ("reply", "outcome"),
    [
        (Reply(("{",)), "bad_pattern"),
        (Reply(('{"word": 3}',)), "bad_pattern"),
        (Reply(('{"word": "ha',), stop="max_tokens"), "cut_short"),
        (Reply((), stop="refusal"), "refused"),
    ],
)
async def test_a_reply_that_cant_be_used_is_counted_and_paid_for(
    server: Server, reply: Reply, outcome: str, caplog: pytest.LogCaptureFixture
) -> None:
    server.replies = [reply]
    with caplog.at_level(logging.WARNING), pytest.raises(BadReply):
        await ask(server)
    assert len(server.asked) == 1
    (written,) = trace.read()
    assert written.outcome == outcome and written.problem
    assert written.output == "".join(reply.pieces)
    assert written.usd_is_exact and spent() == written.usd > 0
    assert written.id in caplog.text


async def test_an_id_that_doesnt_exist_is_dropped_and_counted(server: Server) -> None:
    server.replies = [Reply(('{"word": "haan", "record": "decision-b"}',))]
    assert await ask(server) is None
    (written,) = trace.read()
    assert [(one.kind, one.value) for one in written.dropped] == [("id", "decision-b")]


async def test_our_own_mistake_in_a_check_isnt_hidden(server: Server) -> None:
    def broken(reply: Word, checker: Checker) -> str:
        raise KeyError(reply.word)

    async with server.claude() as claude:
        with pytest.raises(KeyError):
            await claude.ask("judge", PROMPT, "said", reply=Word, check=broken)
    assert [written.outcome for written in trace.read()] == ["bad_check"]


@pytest.mark.parametrize("failure", [429, 529, httpx2.ConnectError("no network")])
async def test_a_try_that_was_turned_away_is_free(server: Server, failure: int | Exception) -> None:
    server.replies = [failure, Reply()]
    assert await ask(server) == "haan"
    first, second = trace.read()
    assert (first.outcome, first.usd, first.attempt) == ("failed", 0, 1)
    assert (second.outcome, second.attempt) == ("ok", 2)
    assert spent() == second.usd


@pytest.mark.parametrize("failure", [500, httpx2.ReadError("cut"), Reply(stop=None), Reply(error="overloaded_error")])
async def test_a_try_that_may_have_been_charged_is_counted_in_full(
    server: Server, failure: Reply | int | Exception
) -> None:
    server.replies = [failure, Reply()]
    assert await ask(server) == "haan"
    first, second = trace.read()
    assert first.outcome == "failed" and first.problem and not first.usd_is_exact
    assert first.usd >= 6000 * 10 / 1e6  # the longest reply
    assert spent() == pytest.approx(first.usd + second.usd)


async def test_it_gives_up_after_three_tries(server: Server) -> None:
    server.replies = [529]
    with pytest.raises(CallFailed, match="529"):
        await ask(server)
    assert [written.attempt for written in trace.read()] == [1, 2, 3]


@pytest.mark.parametrize(
    ("status", "headers"), [(400, {}), (401, {}), (429, {"x-should-retry": "false"}), (429, {"retry-after": "3600"})]
)
async def test_it_doesnt_try_again_when_that_cant_help(server: Server, status: int, headers: dict[str, str]) -> None:
    server.replies, server.answer_headers = [status], headers
    with pytest.raises(CallFailed, match=str(status)):
        await ask(server)
    assert len(server.asked) == 1 and spent() == 0


async def test_a_call_that_takes_too_long_is_stopped(server: Server) -> None:
    server.replies = [Reply(("{", "}"), pause=0.2)]
    claude = server.claude()
    judge = claude.settings.jobs["judge"].model_copy(update={"seconds": 0.3})
    async with server.claude(jobs={"judge": judge}) as claude:
        with pytest.raises(CallFailed, match="too long"):
            await claude.ask("judge", PROMPT, "said", reply=Word, check=word)
    assert len(server.asked) == 1 and spent() > 0


async def test_a_missing_job_is_named(server: Server) -> None:
    async with server.claude() as claude:
        with pytest.raises(ClaudeError, match="sing"):
            await claude.ask("sing", PROMPT, "said", reply=Word, check=word)


# Streamed replies


async def test_a_streamed_reply_comes_in_pieces(server: Server) -> None:
    server.replies = [Reply(("Postgres, ", "kyunki ek server kam hai."), pause=0.05)]
    async with server.claude() as claude:
        pieces = []
        async with claude.stream("answer", PROMPT, "Redis kyun nahi?", check=text) as stream:
            with pytest.raises(RuntimeError):
                _ = stream.answer
            async for piece in stream:
                assert list(trace.read()) == []  # it's still coming in
                pieces.append(piece)
        assert pieces == ["Postgres, ", "kyunki ek server kam hai."]
        assert stream.answer.value == "".join(pieces)
        assert stream.answer.trace.first_ms is not None
        assert stream.answer.trace.first_ms < stream.answer.trace.ms
    assert "format" not in server.asked[0]["output_config"]
    assert spent() == stream.answer.trace.usd > 0


async def test_a_streamed_reply_is_checked_too(server: Server) -> None:
    def quoted(reply: str, checker: Checker) -> str | None:
        return checker.quote(reply, "Sessions in Postgres")

    server.replies = [Reply(("Sessions in Redis",))]
    async with server.claude() as claude, claude.stream("answer", PROMPT, "?", check=quoted) as stream:
        async for _ in stream:
            pass
        assert stream.answer.value is None
        assert len(stream.answer.trace.dropped) == 1


async def test_leaving_a_stream_early_stops_it_and_counts_the_most(server: Server) -> None:
    server.replies = [Reply(("Postgres, ", "kyunki"))]
    async with server.claude() as claude, claude.stream("answer", PROMPT, "?", check=text) as stream:
        async for _ in stream:
            break
    (written,) = trace.read()
    assert (written.outcome, written.output, written.usd_is_exact) == ("interrupted", "Postgres, ", False)
    assert spent() == written.usd >= 2000 * 10 / 1e6  # the longest answer


async def test_a_stream_doesnt_start_again_once_somebody_has_heard_it(server: Server) -> None:
    server.replies = [Reply(("Postgres, ",), error="overloaded_error"), Reply(("Postgres",))]
    heard = []
    async with server.claude() as claude:
        with pytest.raises(CallFailed):
            async with claude.stream("answer", PROMPT, "?", check=text) as stream:
                async for piece in stream:
                    heard.append(piece)
    assert heard == ["Postgres, "] and len(server.asked) == 1


# Offline


async def test_saved_replies_are_replayed_without_a_key_or_cost(
    server: Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replies = Replies(tmp_path / "replies")
    claude = server.claude()
    claude._save, claude._replies = True, replies
    async with claude:
        await claude.ask("judge", PROMPT, "said", stable="records", reply=Word, check=word)
    paid = spent()
    server.asked.clear()

    monkeypatch.delenv("BUILDBERRY_CLAUDE_KEY")
    monkeypatch.setattr("buildberry.settings.AGENT", tmp_path)
    offline = server.claude(offline=True)
    offline._replies = replies
    async with offline:
        answer = await offline.ask("judge", PROMPT, "said", stable="records", reply=Word, check=word)
        assert answer.value == "haan"
        assert answer.trace.offline and answer.trace.usd == 0 and answer.trace.model == "claude-sonnet-5-5"
        with pytest.raises(NoSavedReply):
            await offline.ask("judge", PROMPT, "something else", stable="records", reply=Word, check=word)
    assert server.asked == [] and spent() == paid
    (saved,) = (tmp_path / "replies" / "judge.jsonl").read_text().splitlines()
    assert json.loads(saved)["text"] == '{"word": "haan"}'


def test_the_agents_name_isnt_in_a_saved_reply(tmp_path: Path) -> None:
    name = brand().agent.name
    reply = SavedReply(
        key=key("judge", PROMPT, "", "said"),
        prompt=PROMPT.label,
        model="claude-haiku-5-5",
        stop="end_turn",
        text=f"Hey {name}, {name}tion",
        tokens=Tokens(),
    )
    Replies(tmp_path).save("judge", reply)
    assert "Hey {agent}, " in (tmp_path / "judge.jsonl").read_text()
    assert Replies(tmp_path).find("judge", PROMPT, "", "said") == reply


async def test_a_failed_reply_isnt_saved(server: Server, tmp_path: Path) -> None:
    server.replies = [Reply(("{",))]
    claude = server.claude()
    claude._save, claude._replies = True, Replies(tmp_path / "replies")
    async with claude:
        with pytest.raises(BadReply):
            await claude.ask("judge", PROMPT, "said", reply=Word, check=word)
    assert not (tmp_path / "replies").exists()
