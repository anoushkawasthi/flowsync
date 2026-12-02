import pytest
from pydantic import BaseModel

from buildberry.claude import BadReply, Checker, Prompt, trace
from buildberry.claude.pretend import Reply, Server
from buildberry.commands.traces import run


class Word(BaseModel):
    word: str


def known(reply: Word, checker: Checker) -> bool:
    return checker.known(reply.word, {"decision-a"})


async def test_it_shows_what_went_wrong_and_the_money(server: Server, capsys: pytest.CaptureFixture[str]) -> None:
    server.replies = [Reply(('{"word": "decision-b"}',)), Reply(("{",)), Reply(('{"word": "decision-a"}',))]
    async with server.claude() as claude:
        for _ in range(3):
            try:
                await claude.ask("judge", Prompt("test", 1, "Answer."), "data", reply=Word, check=known)
            except BadReply:
                continue
    (trace.folder() / "2000-01-01.jsonl").write_text("half a li")
    run(problems=True, days=20000)
    shown = capsys.readouterr().out
    assert "judge · test/v1 · claude-sonnet-5-5 · building: 3 calls, 2 good, 1 didn't fit the pattern" in shown
    assert "1 ids that don't exist" in shown and "decision-b" in shown
    assert "building: $0.00 of $50 spent, ok" in shown

    run(which=server.traces[1].id)
    assert '"outcome": "bad_pattern"' in capsys.readouterr().out
