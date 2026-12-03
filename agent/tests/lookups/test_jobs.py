import re
from datetime import UTC, date, datetime, timedelta

import pytest

from buildberry.contracts.steps import AddCard, CardChanges, ChangeCard, Withdraw
from buildberry.lookups.jobs import JobsAsked, run

from .conftest import save_meeting

BEGAN = datetime(2026, 11, 30, 9, tzinfo=UTC)


async def test_the_jobs_of_all_meetings() -> None:
    save_meeting(
        "meeting-new",
        BEGAN,
        AddCard(card="card-a", kind="job", text="Write the pitch", owner="Asha"),
        AddCard(card="card-b", kind="job", text='Review the\n"menu"', owner="Kabir Mehta", due=date(2026, 12, 3)),
        AddCard(card="card-c", kind="job", text="Close the old office", owner="Kabir Mehta"),
        Withdraw(target="card-c", why="Dropped"),
    )
    save_meeting(
        "meeting-old",
        BEGAN - timedelta(days=2),
        AddCard(card="card-a", kind="job", text="Draw the logo", owner="Nila", due=date(2026, 11, 29)),
        ChangeCard(card="card-a", changes=CardChanges(status="done")),
        AddCard(card="card-b", kind="job", text="Book the hall"),
    )

    said = await run(JobsAsked())
    expected = [
        "- Kabir Mehta, due 2026-12-03, open: \"Review the 'menu'\"",
        '- Asha, no due date, open: "Write the pitch"',
        '- nobody yet, no due date, open: "Book the hall"',
    ]
    assert said.startswith("Open jobs from 2 meetings: 3.")
    assert [line for line in said.splitlines() if line.startswith("- ")] == expected

    including_done = await run(JobsAsked(open_only=False))
    assert [line for line in including_done.splitlines() if line.startswith("- ")] == [
        *expected,
        '- Nila, due 2026-11-29, done: "Draw the logo"',
    ]


async def test_a_job_of_two_meetings_is_listed_once_as_it_is_in_the_newest() -> None:
    save_meeting(
        "meeting-new",
        BEGAN,
        AddCard(card="card-a", kind="job", text="Write the menu", owner="Asha", due=date(2026, 12, 4)),
        AddCard(card="card-b", kind="job", text="Book the hall", owner="Asha"),
        ChangeCard(card="card-b", changes=CardChanges(status="done")),
    )
    save_meeting(
        "meeting-old",
        BEGAN - timedelta(days=2),
        AddCard(card="card-a", kind="job", text="Write the menu", owner="Asha", due=date(2026, 12, 1)),
        AddCard(card="card-b", kind="job", text="Book the hall", owner="Asha"),
        AddCard(card="card-c", kind="job", text="Write the menu", owner="Kabir"),
    )
    said = await run(JobsAsked())
    assert said.startswith("Open jobs from 2 meetings: 2.")
    assert [line for line in said.splitlines() if line.startswith("- ")] == [
        '- Asha, due 2026-12-04, open: "Write the menu"',
        '- Kabir, no due date, open: "Write the menu"',
    ]
    assert (await run(JobsAsked(who="Asha", open_only=False))).startswith("Asha's jobs: 2.")


async def test_no_meeting_and_no_jobs() -> None:
    assert await run(JobsAsked()) == "No meeting is saved yet, so there are no jobs."
    save_meeting("meeting-empty", BEGAN, AddCard(card="card-a", kind="idea", text="Reuse the menu"))
    assert await run(JobsAsked()) == "There are no jobs in 1 meeting."


async def test_a_long_list_is_cut_and_counted() -> None:
    save_meeting(
        "meeting-many",
        BEGAN,
        *(
            AddCard(card=f"card-{i}", kind="job", text=f'Job {i}: "check"\n' + "a" * 300, owner="Asha")
            for i in range(1, 41)
        ),
    )

    said = await run(JobsAsked())
    listed = re.findall(r'^- Asha, no due date, open: "Job (\d+): \'check\' a+…"$', said, re.M)
    assert 0 < len(listed) < 40
    assert [int(number) for number in listed] == list(range(40, 40 - len(listed), -1))
    assert f"and {40 - len(listed)} more." in said
    assert said.count('"') == 2 * len(listed)
    assert len(said) <= 1500


@pytest.mark.parametrize(
    "who, expected",
    [
        ("kabir", '- Kabir Mehta, no due date, open: "Write the menu"'),
        ("KABIR", '- Kabir Mehta, no due date, open: "Write the menu"'),
        ("Kabir  Mehta", '- Kabir Mehta, no due date, open: "Write the menu"'),
        ("Kabir Rao", 'Nobody called "Kabir Rao" has a job. The people with jobs are: Asha, Kabir Mehta.'),
        ("Meera", 'Nobody called "Meera" has a job. The people with jobs are: Asha, Kabir Mehta.'),
        ("Asha", "Asha has no open jobs. 1 is done."),
    ],
)
async def test_names(who: str, expected: str) -> None:
    save_meeting(
        "meeting-people",
        BEGAN,
        AddCard(card="card-a", kind="job", text="Write the menu", owner="Kabir Mehta"),
        AddCard(card="card-b", kind="job", text="Book the venue", owner="Asha"),
        ChangeCard(card="card-b", changes=CardChanges(status="done")),
    )
    said = await run(JobsAsked(who=who))
    assert said.splitlines()[-1] == expected
    assert "Book the venue" not in said
