import asyncio
import time
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

from buildberry.bus import Bus
from buildberry.tracker import sheet
from buildberry.tracker.planning import Idea, PlanningProblem, planning_of
from buildberry.tracker.sheet import Row, Sheet, find_place

if TYPE_CHECKING:
    from .conftest import Google

IDEA = Idea(
    id="orchard/pickup",
    text="=SUM(1,2) is a label, not a calculation. 🍎\nTry weekend pickups.",
    who="Asha",
    said_at=datetime(2026, 12, 3, 20, 5, tzinfo=UTC),
    meeting="orchard / review? #1",
)


async def test_retry_adds_one_idea_and_keeps_hand_edits(google: "Google", monkeypatch: pytest.MonkeyPatch) -> None:
    (doc,) = google.do("docs")
    assert doc["title"] == "Orchard jobs Planning"
    assert doc["parents"] == ["team-folder"]
    google.do("edit_doc", doc["id"], "", "Bring a sample bag.")
    google.do("setup")
    before = google.do("posts")
    monkeypatch.setattr(sheet, "SECONDS", 0.3)
    google.do("trouble", "hangs once")

    planning = planning_of(Bus())
    link = await planning.add(IDEA)
    assert google.do("posts") == before + 2
    (saved,) = google.do("docs")
    assert link == f"https://docs.google.com/document/d/{doc['id']}/edit"
    assert saved["text"] == f"Bring a sample bag.\n2026-12-04 · Asha\n{IDEA.text}\nOpen meeting\n"
    assert saved["headings"] == ["2026-12-04 · Asha"]
    assert saved["links"] == [
        {"text": "Open meeting", "url": "https://board.example.ts.net/board?meeting=orchard+%2F+review%3F+%231"}
    ]

    google.do("edit_doc", doc["id"], "Try weekend pickups.", "Try Sunday pickups instead.")
    assert await planning.add(IDEA) == link
    (edited,) = google.do("docs")
    assert edited["text"] == saved["text"].replace("Try weekend pickups.", "Try Sunday pickups instead.")


@pytest.mark.parametrize("trashed", [False, True], ids=["deleted", "trashed"])
async def test_a_missing_doc_is_replaced(google: "Google", trashed: bool) -> None:
    planning = planning_of(Bus())
    old = await planning.add(IDEA)
    (doc,) = google.do("docs")
    google.do("remove_doc", doc["id"], trashed)

    next_idea = Idea(id="orchard/signs", text="Print pickup signs.", said_at=IDEA.said_at)
    new = await planning.add(next_idea)
    docs = google.do("docs")
    (live,) = [item for item in docs if not item["trashed"]]
    assert old != new == f"https://docs.google.com/document/d/{live['id']}/edit"
    assert live["parents"] == doc["parents"] and live["title"] == doc["title"]
    assert live["text"] == "\n2026-12-04\nPrint pickup signs.\n"
    assert docs[:-1] == ([doc | {"trashed": True}] if trashed else [])


async def test_two_ideas_at_once_go_in_the_same_doc(google: "Google") -> None:
    planning = planning_of(Bus())
    another = IDEA.model_copy(update={"id": "orchard/labels", "text": "Use reusable labels.", "who": "Kunal"})
    first, second = await asyncio.gather(planning.add(IDEA), planning.add(another))
    (doc,) = google.do("docs")
    assert first == second == f"https://docs.google.com/document/d/{doc['id']}/edit"
    assert doc["text"].count(IDEA.text) == doc["text"].count(another.text) == 1
    assert set(doc["headings"]) == {"2026-12-04 · Asha", "2026-12-04 · Kunal"}


async def test_an_old_script_takes_jobs_but_not_ideas(google: "Google") -> None:
    google.do("legacy", True)
    place = find_place()
    assert place is not None
    planning = planning_of(Bus())
    with pytest.raises(PlanningProblem, match="follow the upgrade steps") as error:
        await planning.add(IDEA)
    assert error.value.kind == "script"
    assert len(str(error.value).splitlines()) == 1
    async with Sheet(place) as client:
        row = Row(id="orchard/labels", cells={"Task": "Print labels"}, done=False)
        await client.send(time.time_ns() // 1_000_000, (row,))
    assert [job["Task"] for job in google.jobs] == ["Print labels"]
    assert google.do("docs")[0]["text"] == "\n"


async def test_google_is_down(google: "Google") -> None:
    google.do("trouble", "down")
    with pytest.raises(PlanningProblem, match="couldn't confirm") as error:
        await planning_of(Bus()).add(IDEA)
    assert error.value.kind == "network"
    assert google.address not in str(error.value)
    assert google.do("docs")[0]["text"] == "\n"


@pytest.mark.parametrize("trouble", ["before save", "after save"])
async def test_only_a_confirmed_save_returns_the_link(google: "Google", trouble: str) -> None:
    google.do("doc_trouble", trouble)
    planning = planning_of(Bus())
    with pytest.raises(PlanningProblem, match="couldn't confirm") as error:
        await planning.add(IDEA)
    assert error.value.kind == "network"
    assert "made-up-secret" not in str(error.value) and "/macros/" not in str(error.value)
    assert google.do("docs")[0]["text"].count(IDEA.text) == int(trouble == "after save")

    google.do("doc_trouble", None)
    link = await planning.add(IDEA)
    (doc,) = google.do("docs")
    assert link == f"https://docs.google.com/document/d/{doc['id']}/edit"
    assert doc["text"].count(IDEA.text) == 1


@pytest.mark.parametrize("connected", [False, True], ids=["no-address", "no-setup"])
async def test_no_sheet_set_up(new_google: "Google", monkeypatch: pytest.MonkeyPatch, connected: bool) -> None:
    if not connected:
        monkeypatch.setenv(sheet.ADDRESS, "")
    with pytest.raises(PlanningProblem, match="follow the setup steps") as error:
        await planning_of(Bus()).add(IDEA)
    assert error.value.kind == "setup"
    assert new_google.do("posts") == int(connected)
    assert new_google.do("docs") == []


async def test_cleanup_leaves_a_test_idea_edited_by_hand(google: "Google") -> None:
    place = find_place()
    assert place is not None
    idea: dict[str, str | None] = {"id": "test/pickup", "text": "Test pickup.", "day": "2026-12-04"}
    async with Sheet(place) as client:
        await client.add_idea(idea)
        (doc,) = google.do("docs")
        google.do("edit_doc", doc["id"], "Test pickup.", "Asha's pickup notes.")
        assert await client.remove_test_idea(idea) is False
    assert google.do("docs")[0]["text"] == "\n2026-12-04\nAsha's pickup notes.\n"
