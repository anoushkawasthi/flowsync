import asyncio
import re
from datetime import UTC, datetime, timedelta

import pytest

from buildberry.lookups import progress
from buildberry.lookups.progress import ProgressAsked

from .conftest import REPO, TOKEN, FakeGitHub, commit, pull


async def test_what_was_merged_what_waits_and_what_came_alone() -> None:
    github = FakeGitHub(
        merged=[
            pull(2, "nila-dev", "Replace the old menu", hours=26),
            pull(8, "tara-dev", 'Improve\nthe "menu"', hours=3.5),
            pull(9, "dependabot[bot]", "Bump a dependency"),
        ],
        opened=[
            pull(11, "tara-dev", "Finish tests", hours=55, merged=False, draft=True),
            pull(10, "nila-dev", "Sign the menu", hours=23.5, merged=False),
        ],
        commits=[
            commit("a", None, "Nila", "Note the opening hours", hours=13.5),
            commit("b", "tara-dev", "Tara", "Improve the menu (#8)", hours=3.5),
            commit("c", "auto-update", "Updater", "Update the lockfile", hours=2, account="Bot"),
            commit("d", "nila-dev", "Nila", "Brought by a pull request", hours=3),
            commit("e", "tara-dev", "Tara", "Document quick start (#999)\n\nFurther details", hours=2.5),
            commit("f", "tara-dev", "Tara", "Merge pull request #2 from example/menu", hours=26),
            commit("1", "tara-dev", "Tara", "Older unchecked", hours=61),
            commit("2", "tara-dev", "Tara", "Brought by another pull request", hours=16),
            commit("3", "nila-dev", "Nila", "Brought by a third pull request", hours=17),
        ],
        brought={
            "a" * 40: [],
            "d" * 40: [{"merged_at": None}, {"merged_at": "2026-11-30T12:00:00Z"}],
            "e" * 40: [{"merged_at": None}],
            "2" * 40: [{"merged_at": "2026-11-30T12:00:00Z"}],
            "3" * 40: [{"merged_at": "2026-11-30T12:00:00Z"}],
        },
    )
    async with github.progress() as lookup:
        said = await lookup.run(ProgressAsked(days=3))

    assert [line for line in said.splitlines() if line.startswith("- ")] == [
        "- #8 by tara-dev, merged 3 hours ago: \"Improve the 'menu'\"",
        '- #2 by nila-dev, merged 1 day ago: "Replace the old menu"',
        '- #10 by nila-dev, waiting 23 hours: "Sign the menu"',
        '- #11 by tara-dev, a draft, waiting 2 days: "Finish tests"',
        '- eeeeeee by tara-dev, 2 hours ago: "Document quick start (#999)"',
        '- aaaaaaa by Nila, 13 hours ago: "Note the opening hours"',
    ]
    assert "Merged pull requests: 3. Bot pull requests not listed: 1." in said
    assert "Bot commits not listed: 1. Older commits not checked for pull requests: 1." in said
    assert len(github.asked) == 8
    since = next(url.params["since"] for url in github.asked if url.path.endswith("/commits"))
    assert abs(datetime.now(UTC) - datetime.fromisoformat(since) - timedelta(days=3)) < timedelta(seconds=5)
    assert any(url.params.get("q", "").endswith(f"merged:>={since}") for url in github.asked)


async def test_nothing_happened() -> None:
    github = FakeGitHub()
    async with github.progress() as lookup:
        said = await lookup.run(ProgressAsked())

    assert [line for line in said.splitlines() if ": none." in line] == [
        "Merged pull requests: none.",
        "Open pull requests: none.",
        "Commits without a pull request: none.",
    ]
    assert len(github.asked) == 3


async def test_long_lists_are_cut_and_counted() -> None:
    github = FakeGitHub(
        merged=[pull(i, "tara-dev", 'Test "menu"\n' + "y" * 300, hours=42 - i) for i in range(1, 41)]
        + [pull(41, "dependabot[bot]", "Bump a dependency")],
        total_merged=68,
    )
    async with github.progress() as lookup:
        said = await lookup.run(ProgressAsked())

    listed = re.findall(r'^- #(\d+) by tara-dev, .*: "Test \'menu\' y+…"$', said, re.M)
    assert 0 < len(listed) < 40
    assert [int(number) for number in listed] == list(range(40, 40 - len(listed), -1))
    assert f"and {67 - len(listed)} more." in said
    assert "Merged pull requests: 68. Bot pull requests not listed: at least 1." in said
    assert said.count('"') == 2 * len(listed)
    assert len(said) <= 1500


async def test_an_answer_is_kept_for_a_minute(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = 100.0
    monkeypatch.setattr(progress, "monotonic", lambda: clock)
    github = FakeGitHub(merged=[pull(1, "tara-dev", "Old menu")])
    async with github.progress() as lookup:
        first = await lookup.run(ProgressAsked())
        assert "Old menu" in first and len(github.asked) == 3

        github.merged = [pull(2, "tara-dev", "New menu")]
        clock += 59
        assert await lookup.run(ProgressAsked()) == first
        assert len(github.asked) == 3
        assert "New menu" in await lookup.run(ProgressAsked(days=1))
        assert len(github.asked) == 6

        clock += 1
        assert "New menu" in await lookup.run(ProgressAsked())
        assert len(github.asked) == 9


async def test_two_questions_at_once_ask_once() -> None:
    github = FakeGitHub(merged=[pull(1, "tara-dev", "New menu")])
    async with github.progress() as lookup:
        first, second = await asyncio.gather(lookup.run(ProgressAsked()), lookup.run(ProgressAsked()))
    assert first == second and "New menu" in first
    assert len(github.asked) == 3


@pytest.mark.parametrize("down, refuse, message", [(True, None, "can't be reached"), (False, 403, "answered 403")])
async def test_github_does_not_answer(
    down: bool, refuse: int | None, message: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = 100.0
    monkeypatch.setattr(progress, "monotonic", lambda: clock)
    github = FakeGitHub(merged=[pull(1, "tara-dev", "Old menu")])
    async with github.progress() as lookup:
        assert "Old menu" in await lookup.run(ProgressAsked())
        clock += 61
        github.down, github.refuse = down, refuse
        said = await lookup.run(ProgressAsked())
        assert len(said.splitlines()) == 1 and message in said
        assert "Old menu" not in said and TOKEN not in said

        github.down, github.refuse = False, None
        github.merged = [pull(2, "nila-dev", "New menu")]
        assert "New menu" in await lookup.run(ProgressAsked())


@pytest.mark.parametrize(
    "address, valid",
    [
        (REPO, True),
        (f"{REPO}.git", True),
        (f"https://github.com/{REPO}/", True),
        (f"https://github.com/{REPO}.git", True),
        (f"https://GITHUB.com/{REPO}", True),
        (f"git@github.com:{REPO}.git", True),
        (f"ssh://git@github.com/{REPO}.git", True),
        ("", False),
        (f"https://github.example/{REPO}.git", False),
        (f"https://{TOKEN}@github.com/{REPO}.git", False),
    ],
)
async def test_the_address_of_the_repo(address: str, valid: bool) -> None:
    github = FakeGitHub()
    async with github.progress(address) as lookup:
        said = await lookup.run(ProgressAsked())
    if valid:
        assert said.startswith(f"Progress of {REPO} on GitHub")
        assert len(github.asked) == 3
    else:
        assert len(said.splitlines()) == 1 and TOKEN not in said
        assert not github.asked
