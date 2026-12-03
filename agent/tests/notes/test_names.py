"""Which words are somebody's name, and which only look like one."""

import pytest

from buildberry.notes.names import People
from buildberry.notes.words import name_for

TEAM = ("Will Smith", "Mark", "Asha Verma", "Jeet", "Kabir")


@pytest.mark.parametrize(
    "text",
    [
        "Reports will be sent by cron, and we mark them as sent.",
        "A new mark_read column. It will never be deleted.",
        "Will the server restart? Mark all jobs as done. Will it? Rule: Mark it.",
        "Humein asha hai ki cron chalega, aur jeet pakki hai.",
    ],
)
def test_an_ordinary_word_stays(text: str) -> None:
    assert People(TEAM).out_of(text) == text


@pytest.mark.parametrize(
    ("text", "left"),
    [
        ("Reports go out when Will says so.", "Reports go out when a teammate says so."),
        ("Will sends the reports. Mark checks them.", "A teammate sends the reports. A teammate checks them."),
        ("It's mark's job, and @will helps.", "It's a teammate's job, and a teammate helps."),
        ("The list that asha's script makes.", "The list that a teammate's script makes."),
        ("The job asha_queue and the branch asha-queue", "The job a teammate_queue and the branch a teammate-queue"),
        ("will smith and WILL agreed.", "A teammate and a teammate agreed."),
        ("kabir and verma agreed.", "A teammate and a teammate agreed."),
    ],
)
def test_a_name_is_taken_out(text: str, left: str) -> None:
    assert People(TEAM).out_of(text) == left


def test_in_a_title_a_hindi_word_may_be_a_name() -> None:
    people = People(TEAM)
    assert people.out_of("Cron by asha", in_doubt=True) == "Cron by a teammate"
    assert people.out_of("Orders will be kept", in_doubt=True) == "Orders will be kept"


@pytest.mark.parametrize(
    ("typed", "text", "left"),
    [
        ("asha verma", "Verma and Asha agreed.", "A teammate and a teammate agreed."),
        ("Li Xu", "Li asked Xu to list the aux jobs.", "A teammate asked a teammate to list the aux jobs."),
        (
            "Dr. Om Prakash",
            "Om keeps it. Prakash helps the DR site.",
            "A teammate keeps it. A teammate helps the DR site.",
        ),
        ("Asha Backend", "Backend in Go, as Asha said.", "Backend in Go, as a teammate said."),
        ("rahul from backend", "The backend comes from Rahul.", "The backend comes from a teammate."),
    ],
)
def test_however_a_name_was_typed(typed: str, text: str, left: str) -> None:
    assert People({typed}).out_of(text) == left


@pytest.mark.parametrize(
    ("title", "name"),
    [
        ("Orders will be kept", "decision-orders-be-kept"),
        ("Mark all as read", "decision-all-as-read"),
        ("Will asha verma", "decision-untitled"),
        ("As​ha's Ｋａｂｉｒ queue", "decision-s-queue"),
        ("Willing to remark", "decision-willing-to-remark"),
    ],
)
def test_an_id_has_none_of_the_names(title: str, name: str) -> None:
    people = People(TEAM)
    found = name_for("decision", people.out_of_id(title), ())
    assert found == name
    assert not people.are_in_id(found)
