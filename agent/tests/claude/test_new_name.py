"""Saved replies are found whatever the agent is called."""

import json
import shutil
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

from buildberry import brand as names
from buildberry.brand import brand
from buildberry.called import dialogue as called_dialogue
from buildberry.called.name import agents_name
from buildberry.claude import Claude, Trace, new_keys
from buildberry.claude.offline import REPLIES, Replies, SavedReply, key
from buildberry.claude.options import ClaudeSettings, Tokens
from buildberry.claude.prompts import prompt
from buildberry.hearing.dialogue import VERSIONS
from buildberry.judge.cases import load_cases, run
from buildberry.notes import dialogue as notes_dialogue
from buildberry.notes import follow
from buildberry.notes.words import says
from buildberry.places import CONTRACTS
from buildberry.settings import load

if TYPE_CHECKING:
    from buildberry.hearing.dialogue import Version

OTHER = "Bholanath"
PROMPT = prompt("answer", 1)


@pytest.fixture
def rename(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[], None]]:
    """Gives the agent another name, in a copy of brand.json."""

    def forget() -> None:
        brand.cache_clear()
        agents_name.cache_clear()

    def rename() -> None:
        shutil.copy(CONTRACTS / "brand.json", tmp_path)
        written: dict[str, Any] = json.loads((tmp_path / "brand.json").read_text(encoding="utf-8"))
        written["agent"]["name"] = OTHER
        (tmp_path / "brand.json").write_text(json.dumps(written), encoding="utf-8")
        monkeypatch.setattr(names, "CONTRACTS", tmp_path)
        forget()
        assert brand().agent.name == OTHER

    yield rename
    monkeypatch.undo()
    forget()


def offline(traces: list[Trace], replies: Replies | None = None) -> Claude:
    settings = load("claude", ClaudeSettings).model_copy(update={"offline": True})
    return Claude(settings, replies=replies, on_trace=traces.append)


@pytest.mark.parametrize("version", VERSIONS)
async def test_the_answers_and_orders_of_the_dialogue(version: "Version", rename: Callable[[], None]) -> None:
    rename()
    traces: list[Trace] = []
    async with offline(traces, notes_dialogue.replies_to(version)) as claude:
        played = await called_dialogue.play(claude, version)
    assert {trace.job for trace in traces} == {"answer", "orders"}
    assert {trace.outcome for trace in traces} == {"ok"}
    assert len(played.answers) == len(called_dialogue.dialogue(version).answers.calls)


@pytest.mark.parametrize("version", VERSIONS)
async def test_the_notes_of_the_dialogue(
    version: "Version", rename: Callable[[], None], monkeypatch: pytest.MonkeyPatch
) -> None:
    rename()
    monkeypatch.setattr(follow, "TOGETHER", 0.1)
    traces: list[Trace] = []
    async with offline(traces, notes_dialogue.replies_to(version)) as claude:
        await notes_dialogue.play(claude, version)
    assert {trace.job for trace in traces} == {"notes", "record"}
    assert {trace.outcome for trace in traces} == {"ok"}


async def test_the_judges_cases(rename: Callable[[], None]) -> None:
    rename()
    traces: list[Trace] = []
    async with offline(traces) as claude:
        await run(claude, load_cases())
    assert {trace.outcome for trace in traces} == {"ok"}


def test_no_saved_reply_has_the_name_in_it() -> None:
    texts = [path.read_text(encoding="utf-8") for path in REPLIES.rglob("*.jsonl")]
    assert texts
    assert not [text for text in texts if any(says(brand().agent.name, line) for line in text.splitlines())]


def test_the_key_leaves_out_the_name_only_as_a_word(rename: Callable[[], None]) -> None:
    def keys(name: str) -> list[str]:
        texts = (f"Hey {name}, kyun?", f"{name}", f"{name}tion", "Hey, kyun?")
        return [key("answer", PROMPT, text, text) for text in texts]

    before = keys(brand().agent.name)
    rename()
    after = keys(OTHER)
    assert before[:2] == after[:2]
    assert before[2] != after[2]
    assert before[3] == after[3]
    assert len({*after}) == 4


def test_older_replies_get_their_new_key_for_free(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    name = brand().agent.name
    asked = ("answer", PROMPT, f"agent: {name}", "Redis kyun?")
    reply = SavedReply(
        key=new_keys.old_key(*asked),
        prompt=PROMPT.label,
        model="claude-sonnet-5-5",
        stop="end_turn",
        text=f"{name} bolti hai.",
        tokens=Tokens(),
    )
    file = tmp_path / "answer.jsonl"
    file.write_text(f"{reply.model_dump_json()}\n", encoding="utf-8")
    (tmp_path / "asks_again.py").write_text(
        f"""from pathlib import Path
from buildberry.claude.offline import Replies
from buildberry.claude.prompts import prompt
for data in ("Redis kyun?", "Vite kyun?"):
    Replies(Path({str(tmp_path)!r})).find("answer", prompt("answer", 1), {asked[2]!r}, data)
""",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    with pytest.raises(Exception, match="no saved reply"):
        new_keys.run("asks_again")
    (saved,) = map(json.loads, file.read_text(encoding="utf-8").splitlines())
    assert (saved["key"], saved["text"]) == (key(*asked), "{agent} bolti hai.")
    written = file.read_bytes()
    with pytest.raises(Exception, match="no saved reply"):
        new_keys.run("asks_again")
    assert file.read_bytes() == written
