import os
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from buildberry.contracts.steps import AddCard, Author, CardChanges, ChangeCard, Step, Withdraw
from buildberry.hub.engine import HubSettings
from buildberry.hub.server import make_app
from buildberry.hub.state import State
from buildberry.hub.store import Store
from buildberry.places import data_folder

from ..lookups.conftest import save_meeting

BEGAN = datetime(2026, 11, 30, 9, tzinfo=UTC)
SETTINGS = HubSettings(port=8790, pages="", last_words_seconds=1, busy_load=1000, busy_memory_mb=0)


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    for name in os.environ:
        if name.startswith("BUILDBERRY_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("BUILDBERRY_DATA", str(tmp_path / "data"))
    app = make_app(SETTINGS, site=tmp_path / "site", data=data_folder("hub"))
    with TestClient(app, base_url="http://127.0.0.1:8790") as client:
        yield client


def people(client: TestClient) -> list[tuple[str | None, list[tuple[str, str | None, bool]]]]:
    answer = client.get("/api/project/jobs")
    assert answer.status_code == 200
    found: list[dict[str, Any]] = answer.json()
    return [(person["name"], [(job["text"], job["due"], job["done"]) for job in person["jobs"]]) for person in found]


def test_jobs_are_grouped_by_person_open_first_and_nobody_last(client: TestClient) -> None:
    save_meeting(
        "meeting-old",
        BEGAN - timedelta(days=2),
        AddCard(card="card-a", kind="job", text="Draw the logo", owner="kabir  mehta", due=date(2026, 11, 29)),
        ChangeCard(card="card-a", changes=CardChanges(status="done")),
        AddCard(card="card-b", kind="job", text="Book the hall"),
        AddCard(card="card-c", kind="job", text="Ask the canteen", owner="Asha", due=date(2026, 12, 9)),
    )
    save_meeting(
        "meeting-new",
        BEGAN,
        AddCard(card="card-a", kind="job", text="Write the pitch", owner="Asha"),
        AddCard(card="card-b", kind="job", text="Review the\nmenu", owner="Kabir Mehta", due=date(2026, 12, 3)),
        AddCard(card="card-c", kind="job", text="Pay the rent", owner="Asha", due=date(2026, 12, 4)),
        AddCard(card="card-d", kind="job", text="Print the posters", owner="Kabir Mehta"),
        ChangeCard(card="card-d", changes=CardChanges(status="done")),
        AddCard(card="card-e", kind="job", text="Count the chairs", owner=" "),
    )

    assert people(client) == [
        (
            "Asha",
            [
                ("Pay the rent", "2026-12-04", False),
                ("Ask the canteen", "2026-12-09", False),
                ("Write the pitch", None, False),
            ],
        ),
        (
            "Kabir Mehta",
            [
                ("Review the menu", "2026-12-03", False),
                ("Print the posters", None, True),
                ("Draw the logo", "2026-11-29", True),
            ],
        ),
        (None, [("Count the chairs", None, False), ("Book the hall", None, False)]),
    ]
    first = client.get("/api/project/jobs").json()[1]["jobs"][0]
    assert first == {
        "id": "meeting-new/card-b",
        "text": "Review the menu",
        "due": "2026-12-03",
        "done": False,
        "meeting": "meeting-new",
        "meeting_title": "meeting-new",
        "card": "card-b",
    }


def test_a_repeated_job_uses_the_newest_card_for_its_owner(client: TestClient) -> None:
    save_meeting(
        "meeting-old",
        BEGAN - timedelta(days=2),
        AddCard(card="card-a", kind="job", text="review the\nmenu", owner="kabir  mehta", due=date(2026, 11, 29)),
        AddCard(card="card-b", kind="job", text="Review the menu", owner="Asha"),
    )
    save_meeting(
        "meeting-new",
        BEGAN,
        AddCard(card="card-c", kind="job", text="Review the menu", owner="Kabir Mehta", due=date(2026, 12, 3)),
        ChangeCard(card="card-c", changes=CardChanges(status="done")),
    )

    assert people(client) == [
        ("Asha", [("Review the menu", None, False)]),
        ("Kabir Mehta", [("Review the menu", "2026-12-03", True)]),
    ]
    (job,) = client.get("/api/project/jobs").json()[1]["jobs"]
    assert (job["meeting"], job["card"]) == ("meeting-new", "card-c")


def test_withdrawn_jobs_and_other_cards_are_left_out(client: TestClient) -> None:
    save_meeting(
        "meeting-new",
        BEGAN,
        AddCard(card="card-a", kind="job", text="Close the old office", owner="Asha"),
        Withdraw(target="card-a", why="Dropped"),
        AddCard(card="card-b", kind="idea", text="Reuse the menu", owner="Asha"),
        AddCard(card="card-c", kind="job", text="Write the pitch", owner="Asha"),
    )
    assert people(client) == [("Asha", [("Write the pitch", None, False)])]


def test_no_meeting_and_no_jobs(client: TestClient) -> None:
    assert people(client) == []
    save_meeting("meeting-empty", BEGAN, AddCard(card="card-a", kind="idea", text="Reuse the menu"))
    assert people(client) == []


def test_a_job_that_changes_is_read_again(client: TestClient) -> None:
    save_meeting("meeting-new", BEGAN, AddCard(card="card-a", kind="job", text="Write the pitch", owner="Asha"))
    assert people(client) == [("Asha", [("Write the pitch", None, False)])]
    change = ChangeCard(card="card-a", changes=CardChanges(status="done", owner="Kabir"))
    with closing(Store()) as store, store.in_one_piece():
        before = store.load("meeting-new")
        assert before is not None
        step = Step(number=2, at=2000, author=Author(kind="person", name="Asha"), action=change)
        store.save(before, State(meeting=before.meeting, steps=[*before.steps, step]))
    assert people(client) == [("Kabir", [("Write the pitch", None, True)])]


def test_the_jobs_come_from_the_folder_the_hub_keeps_its_meetings_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BUILDBERRY_DATA", str(tmp_path / "sample"))
    save_meeting("meeting-sample", BEGAN, AddCard(card="card-a", kind="job", text="Write the pitch", owner="Asha"))
    sample = data_folder("hub")
    monkeypatch.setenv("BUILDBERRY_DATA", str(tmp_path / "usual"))
    app = make_app(SETTINGS, site=tmp_path / "site", data=sample)
    with TestClient(app, base_url="http://127.0.0.1:8790") as client:
        assert people(client) == [("Asha", [("Write the pitch", None, False)])]
