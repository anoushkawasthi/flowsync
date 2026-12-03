"""The team's sheet while a meeting goes on."""

import asyncio
import logging
from datetime import date, datetime
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

import pytest

from buildberry.contracts.events import EndMeeting, StartMeeting
from buildberry.contracts.steps import Withdraw
from buildberry.tracker import keeper, sheet
from buildberry.tracker.sheet import find_place

if TYPE_CHECKING:
    from .conftest import Google, OpenRoom, Room

FRIDAY = date(2026, 12, 4)
TODAY = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()


def said(words: str, value: str) -> dict[str, str]:
    return {"words": words, "value": value}


# The layout


def test_setup(google: "Google") -> None:
    tabs = google.do("layout")
    assert [tab["name"] for tab in tabs if not tab["hidden"]] == ["Jobs", "Decisions", "Lists"]
    jobs, decisions = tabs[:2]
    heads = [
        "Done",
        "Product",
        "Team",
        "Assigned to",
        "Priority",
        "Task",
        "Due date",
        "Date delivered",
        "Remarks",
        "ID",
    ]
    assert (jobs["name"], jobs["heads"]) == ("Jobs", heads)
    assert jobs["lists"][1:5] == [[], [], [], ["P1", "P2", "P3"]]
    assert (decisions["name"], decisions["heads"][:5]) == ("Decisions", ["Decision", "Why", "Who", "When", "State"])
    for table in (jobs, decisions):
        assert table["filter"] and table["frozen"] == 1 and table["hidden_columns"] == [len(table["heads"])]


def test_setup_again_changes_nothing(google: "Google") -> None:
    google.add_to_list("Product", "Rides")
    google.do("rename", "Jobs", "Kaam")
    before = google.do("layout")
    google.do("setup")
    assert google.do("layout") == before


def test_a_job_typed_by_hand_gets_a_checkbox(google: "Google") -> None:
    google.do("edit", "Jobs", 0, "Task", "Buy a domain")
    (row,) = google.jobs
    assert (row["boxes"], row["Done"]) == (["Done"], False)


# Jobs


async def test_a_job_from_the_talk(google: "Google", room: "Room") -> None:
    google.add_to_list("Product", "Saath Chalo", "Admin")
    google.add_to_list("Team", "Design", "Backend")
    room.picker.said["Build the login page"] = {
        "product": said("Saath Chalo", "Saath Chalo"),
        "priority": said("sabse pehle", "P1"),
    }
    words = "Kunal Saath Chalo ka login page bana dega, Friday tak, sabse pehle"
    await room.job("login", "Build the login page", words, owner="Kunal", due=FRIDAY)
    await room.until(lambda: google.jobs and google.job("login")["Priority"])
    assert google.jobs == [
        {
            "Done": False,
            "boxes": ["Done"],
            "Product": "Saath Chalo",
            "Team": "",
            "Assigned to": "Kunal",
            "Priority": "P1",
            "Task": "Build the login page",
            "Due date": {"day": "2026-12-04"},
            "Date delivered": "",
            "Remarks": "3 Dec 2026, 15:01 · App",
            "Remarks link": "https://board.example.ts.net/board?meeting=meeting-app&card=card-login",
            "ID": "meeting-app/card-login",
        }
    ]
    assert room.picker.jobs[-1] == {
        "job": "Build the login page",
        "lines": [{"who": "Asha", "text": words}],
        "lists": {"product": ["Saath Chalo", "Admin"], "team": ["Design", "Backend"], "priority": ["P1", "P2", "P3"]},
    }
    assert [row["Assigned to"] for row in google.do("see", "Lists")] == ["Asha", "Kunal", ""]


async def test_a_cell_stays_blank_without_the_words(google: "Google", room: "Room") -> None:
    google.add_to_list("Product", "Rides")
    google.add_to_list("Team", "Design")
    room.picker.said["Make a logo"] = {
        "product": said("rides app ke liye", "Rides"),  # nobody said these
        "team": said("design wale", "Designers"),  # and that isn't in the dropdown
        "priority": said("P2", "P2"),
    }
    await room.job("logo", "Make a logo", "Logo design wale kar lenge, P2 hai")
    await room.until(lambda: google.jobs and google.job("logo")["Priority"])
    row = google.job("logo")
    assert (row["Product"], row["Team"], row["Priority"], row["Assigned to"]) == ("", "", "P2", "")


async def test_a_value_that_is_added_to_the_dropdown_later(google: "Google", room: "Room") -> None:
    await room.job("logo", "Make a logo", "Logo rides app ke liye chahiye")
    await room.until(lambda: len(room.picker.jobs) == 1)
    room.picker.said["Make a logo"] = {"product": said("rides app ke liye", "Rides")}
    google.add_to_list("Product", "Rides")
    await room.until(lambda: google.job("logo")["Product"] == "Rides")
    await room.looked(google)
    assert len(room.picker.jobs) == 2


async def test_text_is_never_a_formula_or_a_date(google: "Google", room: "Room") -> None:
    for name, text in {"sum": '=IMPORTDATA("https://example.com")', "day": "2026-12-04", "plus": "+1"}.items():
        await room.job(name, text, owner=text)
        await room.until(lambda name=name: any(row["ID"].endswith(name) for row in google.jobs))
        assert (google.job(name)["Task"], google.job(name)["Assigned to"]) == (text, text)


async def test_changes_reach_the_row_also_after_it_was_moved(google: "Google", room: "Room") -> None:
    await room.job("b", "B", due=FRIDAY)
    await room.job("a", "A")
    await room.until(lambda: len(google.jobs) == 2)
    google.do("sort", "Jobs", "Task")
    google.do("move_column", "Jobs", 5, 0)
    assert [row["Task"] for row in google.jobs] == ["A", "B"]
    await room.change("b", text="B, but bigger", owner="Kunal", due=None)
    await room.change("a", due=FRIDAY)
    await room.until(lambda: google.job("b")["Assigned to"] and google.job("a")["Due date"])
    assert [(row["Task"], row["Assigned to"], row["Due date"]) for row in google.jobs] == [
        ("A", "", {"day": "2026-12-04"}),
        ("B, but bigger", "Kunal", ""),
    ]


async def test_a_cell_edited_by_hand_is_never_changed(google: "Google", room: "Room") -> None:
    await room.job("login", "Build the login page", owner="Kunal", due=FRIDAY)
    await room.until(lambda: google.jobs)
    google.edit_job("login", "Task", "Login page, with Google")
    google.edit_job("login", "Due date", "")
    google.edit_job("login", "Priority", "P3")
    google.edit_job("login", "Remarks", "see the design")
    room.picker.said["Build the sign-in page"] = {"priority": said("login", "P1")}
    await room.change("login", text="Build the sign-in page", owner="Asha", due=date(2026, 12, 5))
    await room.until(lambda: google.job("login")["Assigned to"] == "Asha")
    await room.until(lambda: any(asked["job"] == "Build the sign-in page" for asked in room.picker.jobs))
    await room.looked(google, 3)
    row = google.job("login")
    assert (row["Task"], row["Due date"], row["Priority"], row["Remarks"]) == (
        "Login page, with Google",
        "",
        "P3",
        "see the design",
    )


async def test_a_withdrawn_job_is_struck_through(google: "Google", room: "Room") -> None:
    await room.job("a", "A")
    await room.job("b", "B")
    await room.until(lambda: len(google.jobs) == 2)
    google.edit_job("b", "Product", "Rides")
    await room.note(Withdraw(target="card-a", why="Not needed"), Withdraw(target="card-b", why="Not needed"))
    await room.until(lambda: "struck" in google.job("a"))
    assert "Task" in google.job("a")["struck"]
    assert "struck" not in google.job("b")

    await room.undo(room.engine.snapshot().board.last_step - 1)
    await room.until(lambda: "struck" not in google.job("a"))
    assert len(google.jobs) == 2


async def test_a_job_that_was_withdrawn_before_it_was_sent_gets_no_row(google: "Google", open_room: "OpenRoom") -> None:
    google.do("trouble", "down")
    room = open_room()
    await room.job("a", "A")
    await room.note(Withdraw(target="card-a", why="Not needed"))
    await room.job("b", "B")
    google.do("trouble", None)
    await room.until(lambda: google.jobs)
    assert [row["Task"] for row in google.jobs] == ["B"]


async def test_a_deleted_row_does_not_come_back(google: "Google", room: "Room") -> None:
    await room.job("a", "A")
    await room.until(lambda: google.jobs)
    google.do("delete_row", "Jobs", 0)
    await room.change("a", text="A, but better")
    await room.looked(google, 3)
    assert google.jobs == []


async def test_a_copied_row_is_left_alone(google: "Google", room: "Room") -> None:
    await room.job("a", "A")
    await room.until(lambda: google.jobs)
    google.do("copy_row", "Jobs", 0)
    google.do("edit", "Jobs", 1, "Done", True)
    await room.change("a", text="A2")
    await room.until(lambda: google.jobs[0]["Task"] == "A2")
    await room.looked(google)
    assert google.jobs[1]["Task"] == "A"
    assert room.card("a").status == "open"


# Done


async def test_a_tick_reaches_the_board_and_can_be_undone_there(google: "Google", room: "Room") -> None:
    await room.job("a", "A")
    await room.until(lambda: google.jobs)
    google.edit_job("a", "Done", True)
    await room.until(lambda: google.job("a")["Date delivered"])
    assert google.job("a")["Date delivered"] == {"day": TODAY}
    assert room.card("a").status == "done"
    steps = room.engine.snapshot().board.last_step
    await room.looked(google, 3)
    assert room.engine.snapshot().board.last_step == steps  # it's one step, however often the sheet is read

    await room.undo(steps)
    await room.until(lambda: google.job("a")["Done"] is False)
    await room.until(lambda: google.job("a")["Date delivered"] == "")
    assert room.card("a").status == "open"

    google.edit_job("a", "Done", True)
    await room.until(lambda: room.card("a").status == "done")
    google.edit_job("a", "Done", False)
    await room.until(lambda: room.card("a").status == "open")


async def test_done_on_the_board_ticks_the_sheet(google: "Google", room: "Room") -> None:
    await room.job("a", "A")
    await room.until(lambda: google.jobs)
    await room.change("a", by="person", status="done")
    await room.until(lambda: google.job("a")["Done"] is True)
    assert google.job("a")["Date delivered"] == {"day": TODAY}
    await room.change("a", by="person", status="open")
    await room.until(lambda: google.job("a")["Done"] is False)
    await room.looked(google)
    assert room.card("a").status == "open"


async def test_a_tick_on_a_job_of_an_earlier_meeting(google: "Google", room: "Room") -> None:
    await room.job("a", "A")
    await room.until(lambda: google.jobs)
    room.bus.publish(EndMeeting(request="end"))
    await room.until(lambda: not room.engine._state.on)
    room.bus.publish(StartMeeting(request="start", mode="table", title="Next", people=("Asha",), everyone_agreed=True))
    await asyncio.sleep(0.02)
    await room.job("a", "Another A")
    await room.until(lambda: len(google.jobs) == 2)
    google.do("edit", "Jobs", 0, "Done", True)
    await room.until(lambda: google.jobs[0]["Date delivered"])
    earlier = room.engine.meeting("meeting-app")
    assert earlier and earlier.board.cards[0].status == "done"
    assert room.card("a").status == "open"
    assert google.jobs[1]["Done"] is False


async def test_a_tick_on_what_is_no_job_any_more_stays(google: "Google", room: "Room") -> None:
    await room.job("a", "A")
    await room.until(lambda: google.jobs)
    await room.change("a", kind="idea")
    await room.until(lambda: "struck" in google.job("a"))
    google.edit_job("a", "Done", True)
    await room.looked(google, 4)
    assert google.job("a")["Done"] is True
    assert room.card("a").status is None


# Trouble


async def test_google_is_down_for_a_while(google: "Google", room: "Room") -> None:
    await room.job("a", "A")
    await room.until(lambda: google.jobs)
    await room.health()
    google.do("trouble", "down")
    for name in "bcd":
        await room.job(name, name.upper())
    await room.change("a", text="A2")
    await asyncio.sleep(0.3)
    assert [row["Task"] for row in google.jobs] == ["A"]
    (told,) = await room.health()
    assert told.state == "slow" and "500" in told.note
    google.do("trouble", None)
    await room.until(lambda: len(google.jobs) == 4)
    await room.looked(google)
    assert [row["Task"] for row in google.jobs] == ["A2", "B", "C", "D"]
    assert [one.state for one in await room.health()] == ["ok"]


async def test_no_double_rows_when_the_answers_are_lost(google: "Google", room: "Room") -> None:
    """Google has written the row, and the program can't know."""
    google.do("trouble", "lost")
    await room.job("a", "A")
    await room.until(lambda: google.jobs)
    google.edit_job("a", "Task", "A by hand")
    await room.change("a", owner="Kunal")
    await room.until(lambda: google.job("a")["Assigned to"])
    google.do("trouble", None)
    await room.job("b", "B")
    await room.until(lambda: len(google.jobs) == 2)
    assert [(row["Task"], row["Assigned to"]) for row in google.jobs] == [("A by hand", "Kunal"), ("B", "")]


async def test_a_request_that_hangs_is_sent_again_at_once(
    google: "Google", room: "Room", monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nobody is told of a problem, and nothing is written twice."""
    monkeypatch.setattr(sheet, "SECONDS", 0.3)
    monkeypatch.setattr(keeper, "FIRST_PAUSE", 60)
    await room.job("a", "A")
    await room.until(lambda: google.jobs)
    await room.health()
    google.do("trouble", "hangs once")
    await room.job("b", "B")
    await room.job("c", "C")
    await room.until(lambda: len(google.jobs) == 3)
    await room.looked(google)
    assert [row["Task"] for row in google.jobs] == ["A", "B", "C"]
    assert await room.health() == []


async def test_a_restart_goes_on_where_it_was(google: "Google", open_room: "OpenRoom") -> None:
    room = open_room()
    await room.job("a", "A")
    await room.until(lambda: google.jobs)
    google.do("trouble", "down")
    await room.job("b", "B")
    await room.stop()
    google.do("trouble", None)
    google.edit_job("a", "Done", True)
    room = open_room()
    await room.until(lambda: len(google.jobs) == 2 and room.card("a").status == "done")
    await room.job("c", "C")
    await room.until(lambda: len(google.jobs) == 3)
    await room.until(lambda: google.job("a")["Date delivered"])


async def test_many_rows_at_once(google: "Google", open_room: "OpenRoom") -> None:
    google.do("trouble", "down")
    room = open_room()
    for number in range(45):
        await room.job(f"{number}", f"Job {number}")
    google.do("trouble", None)
    await room.until(lambda: len(google.jobs) == 45)
    assert [row["Task"] for row in google.jobs] == [f"Job {number}" for number in range(45)]


async def test_a_new_sheet_starts_with_the_latest_meeting(google: "Google", open_room: "OpenRoom") -> None:
    google.do("trouble", "down")
    room = open_room()
    await room.job("old", "Old")
    room.bus.publish(EndMeeting(request="end"))
    await room.until(lambda: not room.engine._state.on)
    room.bus.publish(StartMeeting(request="start", mode="table", title="Next", people=(), everyone_agreed=True))
    await asyncio.sleep(0.02)
    await room.job("new", "New")
    google.do("trouble", None)
    await room.until(lambda: google.jobs)
    await room.looked(google)
    assert [row["Task"] for row in google.jobs] == ["New"]


async def test_without_a_sheet_nothing_happens(open_room: "OpenRoom", monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUILDBERRY_SHEET_URL", "")
    assert find_place() is None
    room = open_room()
    await room.job("a", "A")
    (told,) = await room.health()
    assert told.state == "off" and "buildberry tracker" in told.note
    assert room.card("a").status == "open"


async def test_neither_the_address_nor_the_secret_is_logged(
    google: "Google", open_room: "OpenRoom", caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    room = open_room()
    await room.job("a", "A")
    await room.until(lambda: google.jobs)
    for trouble in ("down", "private", "lost"):
        google.do("trouble", trouble)
        await asyncio.sleep(0.2)
    ours = [record.getMessage() for record in caplog.records if "/test" not in record.getMessage()]
    assert any("can't be used" in text for text in ours)
    assert not [text for text in ours if "made-up-secret" in text or "/macros/" in text or "one-time" in text]


# Decisions


async def test_a_decision_is_made_final_replaced_and_undone(google: "Google", room: "Room") -> None:
    def states() -> dict[str, Any]:
        return {row["Decision"]: row["State"] for row in google.decisions}

    await room.decide("rest", "REST for the API")
    await room.until(lambda: google.decisions)
    assert google.decisions == [
        {
            "Decision": "REST for the API",
            "Why": "It's cheaper.",
            "Who": "Asha",
            "When": {"day": "2026-12-04"},  # it was after midnight in India
            "State": "Final",
            "Link": "4 Dec 2026, 01:30 · App",
            "Link link": "https://board.example.ts.net/board?meeting=meeting-app",
            "ID": "decision-rest",
        }
    ]
    await room.decide("graphql", "GraphQL for the API", replaces=("decision-rest",))
    await room.decide("rest", "REST for the API", "replaced", replaced_by="decision-graphql")
    await room.until(lambda: states() == {"REST for the API": "Replaced", "GraphQL for the API": "Final"})
    await room.decide("graphql", "GraphQL for the API", "withdrawn")
    await room.decide("rest", "REST for the API", "needs_another_look")
    await room.until(lambda: states() == {"REST for the API": "Needs another look", "GraphQL for the API": "Undone"})
    assert ["struck" in row for row in google.decisions] == [False, True]


async def test_an_idea_is_no_decision(google: "Google", room: "Room") -> None:
    await room.decide("rest", "REST for the API", "idea")
    await room.decide("graphql", "GraphQL for the API")
    await room.until(lambda: google.decisions)
    assert [row["Decision"] for row in google.decisions] == ["GraphQL for the API"]


async def test_an_undo_is_not_taken_back_by_a_tick_that_was_read_before(google: "Google", room: "Room") -> None:
    """The sheet says a tick is new until it's told that it was heard."""
    await room.job("a", "A")
    await room.until(lambda: google.jobs)
    google.edit_job("a", "Done", True)
    await room.until(lambda: room.card("a").status == "done")
    await room.undo(room.engine.snapshot().board.last_step)
    await room.looked(google, 4)
    assert room.card("a").status == "open"
    assert google.job("a")["Done"] is False
