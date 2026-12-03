"""What becomes of Claude's reply to the question for a record."""

from typing import TYPE_CHECKING, Any

import pytest

from buildberry.contracts.decision import DateCheck, NumberCheck, VersionCheck
from buildberry.notes.names import People
from buildberry.publish.shared import for_the_repo

if TYPE_CHECKING:
    from .conftest import Room, Rooms


async def record_of(room: "Room", said: str, **values: Any) -> None:
    """Somebody says this, and it becomes final with these values in Claude's reply."""
    decided = [{"card": "o", "settles": "It's settled.", "lines": ["line-1"]}]
    card = room.new("Reports by cron", name="o")
    await room.hear(1, said, {"heard": [], "decided": decided, "new": [card], "changes": [], "withdraw": []})
    await room.answer("final", room.a_record(**values))


async def test_what_nobody_said_is_left_out_and_counted(room: "Room") -> None:
    condition = {"kind": "number", "what": "reports", "comparison": "below", "value": "50"}
    await record_of(
        room,
        "Cron se bhejenge, kyunki woh simple hai.",
        why=[{"text": "It's simple.", "said": "woh simple hai"}, {"text": "It's cheap.", "said": "woh sasta hai"}],
        rejected=[{"option": "Queue", "why": "", "said": "queue nahi"}],
        conditions=[condition | {"text": "While it's under 50.", "said": "pachaas se kam"}],
        deciding_words="never said",
    )
    shared, moment = room.record.shared, room.record.private.moment
    assert (shared.why, shared.rejected, shared.conditions) == ("It's simple.", (), ())
    assert moment is not None
    assert moment.words == "Cron se bhejenge, kyunki woh simple hai.", "the whole line, when the words aren't in it"
    assert {one.value for one in room.server.traces[-1].dropped} == {
        "woh sasta hai",
        "queue nahi",
        "pachaas se kam",
        "never said",
    }


async def test_a_decision_whose_talk_was_deleted_still_gets_its_record(room: "Room") -> None:
    decided = [{"card": "o", "settles": "It's settled.", "lines": ["line-1"]}]
    card = room.new("Reports by cron", name="o")
    reply = {"heard": [], "decided": decided, "new": [card], "changes": [], "withdraw": []}
    await room.hear(1, "Cron se bhejenge.", reply)
    room.notes._state.lines.clear()
    await room.answer("final")
    assert room.record.shared.title == "Reports by cron", "from the board alone"
    assert room.record.private.moment is None


async def test_an_option_is_turned_down_once(room: "Room") -> None:
    said = "Cron se. Queue mehenga hai aur slow bhi."
    expensive = {"option": "Queue", "why": "It's expensive.", "said": "Queue mehenga hai"}
    slow = {"option": "queue", "why": "It's slow.", "said": "slow bhi"}
    await record_of(room, said, rejected=[expensive, slow])
    (one,) = room.record.shared.rejected
    assert (one.option, one.why) == ("Queue", "It's expensive. It's slow.")


async def test_no_names_in_the_half_for_the_repo(room: "Room") -> None:
    await record_of(
        room,
        "Cron se, Asha ne bola hai.",
        title="Asha's cron job",
        choice="Kabir sends the reports by cron.",
        why=[{"text": "ASHA said so.", "said": "Asha ne bola hai"}],
        deciding_words="Cron se",
    )
    text = room.record.shared.model_dump_json().casefold()
    assert "asha" not in text
    assert "kabir" not in text
    assert room.record.shared.choice == "A teammate sends the reports by cron."


@pytest.mark.parametrize("by_claude", [True, False])
async def test_no_part_of_a_full_name_in_the_half_for_the_repo(rooms: "Rooms", by_claude: bool) -> None:
    rooms.earlier_meeting("Rohan Mehta")
    room = rooms.open("Asha Verma", "Will Smith")
    text = "Verma's cron job for Asha, Smith, Mehta and Zubin will run daily"
    card = room.new(text, name="o")
    reply = {"heard": [], "new": [card], "changes": [], "withdraw": []}
    decided = [{"card": "o", "settles": "It's settled.", "lines": ["line-1"]}]
    await room.hear(1, "Cron se, Verma ne bola hai.", reply | {"decided": decided})
    written = room.a_record(
        title=text,
        choice="Will keeps the cron job, and it will run daily.",
        why=[{"text": "Verma said so.", "said": "Verma ne bola hai"}],
        areas=["Smith's reports"],
        deciding_words="Cron se",
    )
    await room.answer("final", written if by_claude else {}, by="Zubin Patel")
    shared = room.record.shared
    assert shared.id == "decision-a-teammate-s-cron-job-for-a-teammate-a-teammate"
    assert shared.title == "A teammate's cron job for a teammate, a teammate, a teammate and a teammate will run daily"
    if by_claude:
        assert shared.choice == "A teammate keeps the cron job, and it will run daily."
        assert (shared.why, shared.covers.areas) == ("A teammate said so.", ("A teammate's reports",))
    everybody = People({"Asha Verma", "Will Smith", "Rohan Mehta", "Zubin Patel"})
    assert for_the_repo(room.record, everybody) == shared, "nothing is left to take out when it's saved in the repo"
    assert not everybody.are_in_id(shared.id)


@pytest.mark.parametrize(
    ("kind", "value", "check"),
    [
        ("number", "1,000", NumberCheck(what="x", comparison="below", value=1000)),
        ("number", "a thousand", None),
        ("date", "2027-01-31", DateCheck.model_validate({"comparison": "below", "value": "2027-01-31"})),
        ("date", "January", None),
        ("version", "16.0.0", VersionCheck(what="x", comparison="below", value="16.0.0")),
        ("only_a_person_can_tell", "", None),
    ],
)
async def test_a_condition_for_a_computer(room: "Room", kind: str, value: str, check: Any) -> None:
    condition = {"kind": kind, "what": "x", "comparison": "below", "value": value}
    await record_of(room, "Abhi ke liye cron.", conditions=[condition | {"text": "For now.", "said": "abhi ke liye"}])
    (found,) = room.record.shared.conditions
    assert (found.text, found.check) == ("For now.", check)
