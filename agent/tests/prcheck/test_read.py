import json
from typing import Any

import pytest

from buildberry.contracts.decision import DECISIONS_FOLDER
from buildberry.contracts.pr_check import ChangedFile, ChangedLine
from buildberry.places import CONTRACTS
from buildberry.prcheck.github import GitHubError
from buildberry.prcheck.options import settings
from buildberry.prcheck.pretend import HEAD, MAIN, REPO, FakeGitHub
from buildberry.prcheck.read import changed_lines, read_pull_request

SAMPLE = json.loads((CONTRACTS / "samples" / "pull-requests.json").read_text(encoding="utf-8"))[0]["input"]


def decision_files(decisions: list[dict[str, Any]]) -> dict[str, str]:
    return {f"{DECISIONS_FOLDER}/{one['id']}.json": json.dumps(one) for one in decisions}


FILES = [
    {
        "filename": "web/orders/updates.ts",
        "status": "modified",
        "changes": 3,
        "patch": "@@ -3,4 +3,5 @@ export\n"
        " export function watchOrder(id: string) {\n"
        "-  setInterval(poll, 5000);\n"
        "+  const socket = new WebSocket(url);\n"
        "+  socket.onmessage = show;\n"
        " }",
    },
    {
        "filename": "server/cache.ts",
        "status": "added",
        "changes": 2,
        "patch": "@@ -0,0 +1,2 @@\n"
        "+import Redis from 'ioredis';\n"
        "+export const cache = new Redis();\n"
        "\\ No newline at end of file",
    },
    {
        "filename": "server/orders/list.ts",
        "previous_filename": "server/orders.ts",
        "status": "renamed",
        "changes": 2,
        "patch": "@@ -10,2 +10,2 @@\n-const limit = 50;\n+const limit = 20;\n return limit;",
    },
    {"filename": "server/old.ts", "previous_filename": "server/older.ts", "status": "renamed", "changes": 0},
    {"filename": "server/poll.ts", "status": "removed", "changes": 2, "patch": "@@ -1,2 +0,0 @@\n-a\n-b"},
    {"filename": "web/logo.png", "status": "added", "changes": 0},
]


async def read(hub: FakeGitHub) -> Any:
    async with hub.github() as github:
        return await read_pull_request(github, REPO, 12, settings())


async def test_a_made_up_pull_request_becomes_the_right_input() -> None:
    hub = FakeGitHub(main=decision_files(SAMPLE["decisions"]), files=FILES, body="Uses a socket now.")
    check = await read(hub)
    assert (check.repo, check.number, check.title, check.body) == (REPO, 12, hub.title, "Uses a socket now.")
    assert (check.base, check.head) == (MAIN, HEAD)
    assert [one.id for one in check.decisions] == sorted(one["id"] for one in SAMPLE["decisions"])
    assert check.files == (
        ChangedFile(
            path="web/orders/updates.ts",
            change="changed",
            lines=(
                ChangedLine(kind="same", number=3, text="export function watchOrder(id: string) {"),
                ChangedLine(kind="removed", number=4, text="  setInterval(poll, 5000);"),
                ChangedLine(kind="added", number=4, text="  const socket = new WebSocket(url);"),
                ChangedLine(kind="added", number=5, text="  socket.onmessage = show;"),
                ChangedLine(kind="same", number=6, text="}"),
            ),
            complete=True,
        ),
        ChangedFile(
            path="server/cache.ts",
            change="added",
            lines=(
                ChangedLine(kind="added", number=1, text="import Redis from 'ioredis';"),
                ChangedLine(kind="added", number=2, text="export const cache = new Redis();"),
            ),
            complete=True,
        ),
        ChangedFile(
            path="server/orders/list.ts",
            old_path="server/orders.ts",
            change="renamed",
            lines=(
                ChangedLine(kind="removed", number=10, text="const limit = 50;"),
                ChangedLine(kind="added", number=10, text="const limit = 20;"),
                ChangedLine(kind="same", number=11, text="return limit;"),
            ),
            complete=True,
        ),
        ChangedFile(path="server/old.ts", old_path="server/older.ts", change="renamed", lines=(), complete=True),
        ChangedFile(
            path="server/poll.ts",
            change="removed",
            lines=(ChangedLine(kind="removed", number=1, text="a"), ChangedLine(kind="removed", number=2, text="b")),
            complete=True,
        ),
        ChangedFile(path="web/logo.png", change="added", lines=(), complete=False),
    )


async def test_decisions_come_from_the_main_branch_even_when_the_pull_request_changes_them() -> None:
    final = next(one for one in SAMPLE["decisions"] if one["id"] == "decision-poll-for-orders")
    withdrawn = {**final, "status": "withdrawn"}
    planted = {**final, "id": "decision-use-websocket", "title": "WebSocket for everything"}
    head = decision_files([withdrawn, planted])
    patch = "@@ -1 +1 @@\n-" + json.dumps(final) + "\n+" + json.dumps(withdrawn)
    changed = {"filename": f"{DECISIONS_FOLDER}/decision-poll-for-orders.json", "status": "modified", "patch": patch}
    hub = FakeGitHub(main=decision_files([final]), head=head, files=[changed])
    check = await read(hub)
    assert [(one.id, one.status) for one in check.decisions] == [("decision-poll-for-orders", "final")]
    assert all(HEAD not in path for _, path in hub.asked)
    assert any(f"ref={MAIN}" in path for _, path in hub.asked)


async def test_a_large_file_is_cut_and_marked_and_the_rest_is_still_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUILDBERRY_PRCHECK_MOST_LINES_PER_FILE", "3")
    big = {"filename": "big.ts", "status": "added", "patch": "@@ -0,0 +1,5 @@\n" + "\n".join(["+x"] * 5)}
    hub = FakeGitHub(files=[big, FILES[1]])
    check = await read(hub)
    assert [(one.path, len(one.lines), one.complete) for one in check.files] == [
        ("big.ts", 3, False),
        ("server/cache.ts", 2, True),
    ]


async def test_past_the_limit_for_the_whole_pull_request_files_have_no_lines(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUILDBERRY_PRCHECK_MOST_LINES", "2")
    hub = FakeGitHub(files=[FILES[1], FILES[4]])
    check = await read(hub)
    assert [(one.path, len(one.lines), one.complete) for one in check.files] == [
        ("server/cache.ts", 2, True),
        ("server/poll.ts", 0, False),
    ]


async def test_a_file_that_isnt_a_decision_is_left_out() -> None:
    main = decision_files(SAMPLE["decisions"][:1]) | {f"{DECISIONS_FOLDER}/broken.json": "{"}
    check = await read(FakeGitHub(main=main, files=FILES))
    assert [one.id for one in check.decisions] == [SAMPLE["decisions"][0]["id"]]


async def test_a_repo_without_decisions_has_none() -> None:
    assert (await read(FakeGitHub(files=FILES))).decisions == ()


async def test_when_github_cant_be_reached_it_says_so() -> None:
    with pytest.raises(GitHubError, match="can't be reached"):
        await read(FakeGitHub(down=True))


def test_lines_before_the_first_hunk_and_no_newline_markers_are_skipped() -> None:
    lines = changed_lines("diff --git a b\n@@ -5 +5 @@\n-old\r\n+new\n\\ No newline at end of file")
    assert lines == [ChangedLine(kind="removed", number=5, text="old"), ChangedLine(kind="added", number=5, text="new")]
