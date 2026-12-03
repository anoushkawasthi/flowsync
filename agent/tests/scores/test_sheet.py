"""The spreadsheet: written, filled in by somebody, read back, and two copies made into one."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook, load_workbook

from buildberry.brand import brand
from buildberry.scores import sheet
from buildberry.scores.settle import compare
from buildberry.scores.sheet import CALLS, HANDS, HOW, TALK, Called, Form, Place, SheetError, Thing

from .small import held

NAME = brand().agent.name
SAID = (
    "Login?",
    "=OTP mehenga hai.",
    "Password final.",
    f"{NAME}, note kar lo.",
    "Main karunga.",
    f"{NAME} accha hai.",
)


def empty() -> Form:
    return sheet.empty_form(held(*SAID))


def filled(by: str = "Asha", **other: Any) -> Form:
    form = empty()
    form.by = by
    form.things = [Thing("final", 3, 1, "a password"), Thing("job", 5, 5, "Asha"), Thing("idea", 5, 5)]
    form.places = [Place(1, 2, noticed=False, words="the cost")]
    form.calls = [Called(4, True), Called(6, False)]
    for name, value in other.items():
        setattr(form, name, value)
    return form


def changed(path: Path, change: Callable[[Workbook], None]) -> Path:
    book = load_workbook(path)
    change(book)
    book.save(path)
    return path


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    path = tmp_path / "copy.xlsx"
    sheet.write(filled(), path)
    return path


def test_the_empty_one_has_every_line_and_a_list_to_choose_from(tmp_path: Path) -> None:
    path = tmp_path / "labels.xlsx"
    sheet.write(empty(), path)
    book = load_workbook(path)
    assert book.sheetnames == [HOW, TALK, HANDS, CALLS]
    talk = book[TALK]
    assert [cell.value for cell in talk[2]][:5] == [1, "0:05", "Asha", "Login?", None]
    assert talk.max_row == len(SAID) + 1
    lists = {rule.formula1: str(rule.sqref) for rule in talk.data_validations.dataValidation if rule.type == "list"}
    assert list(lists) == ['"final,idea,open,job,nothing"']
    assert "E2:E7" in " ".join(str(rule.sqref) for rule in talk.data_validations.dataValidation)
    assert [row[0] for row in book[CALLS].iter_rows(min_row=2, values_only=True) if row[0]] == [4, 6]


def test_what_people_said_is_never_a_formula(copy: Path) -> None:
    cell = load_workbook(copy)[TALK]["D3"]
    assert (cell.value, cell.data_type) == ("=OTP mehenga hai.", "s")


def test_it_comes_back_as_it_was_filled_in(copy: Path) -> None:
    form, right = sheet.read(copy), filled()
    assert (form.meeting, form.by) == (right.meeting, right.by)
    assert (form.rows, form.things, form.places, form.calls) == (right.rows, right.things, right.places, right.calls)


def test_numbers_may_come_as_text_and_the_rows_in_any_order(copy: Path) -> None:
    def sort(book: Workbook) -> None:
        talk = book[TALK]
        rows = [list(row) for row in talk.iter_rows(min_row=2, values_only=True)]
        for at, row in enumerate(reversed(rows), start=2):
            for column, value in enumerate(row, start=1):
                talk.cell(at, column).value = f"{value}.0" if column == 6 and value else value
            talk.cell(at, 1).value = str(row[0])
            talk.cell(at, 5).value = str(row[4]).capitalize() if row[4] else None

    form = sheet.read(changed(copy, sort))
    assert form.things == filled().things
    assert [row.number for row in form.rows] == [1, 2, 3, 4, 5, 6]


def test_every_mistake_is_named_with_its_place(copy: Path) -> None:
    def spoil(book: Workbook) -> None:
        book[TALK]["E2"] = "maybe"
        book[TALK]["F4"] = 5
        book[HANDS]["C2"] = 99
        book[CALLS]["E2"] = None

    with pytest.raises(SheetError) as problem:
        sheet.read(changed(copy, spoil))
    said = str(problem.value)
    assert "Talk, row 2: “maybe”" in said
    assert "Talk, row 4: the talk can't have begun in line 5" in said
    assert "Raised hand, row 2: “99”" in said
    assert "Calls, row 2: choose yes or no" in said


def test_another_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(SheetError, match="There's no file"):
        sheet.read(tmp_path / "none.xlsx")
    (tmp_path / "talk.csv").write_text("Line,Time\n")
    with pytest.raises(SheetError, match="has to be an Excel file"):
        sheet.read(tmp_path / "talk.csv")
    Workbook().save(tmp_path / "other.xlsx")
    with pytest.raises(SheetError, match="has no sheet"):
        sheet.read(tmp_path / "other.xlsx")


def test_one_thing_marked_in_two_lines_is_pointed_out() -> None:
    assert sheet.may_be_one(filled(things=[Thing("final", 2, 2), Thing("final", 3, 3)]))
    assert not sheet.may_be_one(filled(things=[Thing("final", 2, 2), Thing("job", 3, 3), Thing("job", 5, 5)]))


# Two copies


def test_two_people_who_agree_are_done() -> None:
    compared = compare(filled("Asha"), filled("Ravi"))
    assert (compared.differ, compared.settled.to_settle) == ([], {})
    assert (compared.things, compared.places, compared.calls) == ((3, 3), (1, 1), (2, 2))
    assert compared.settled.things == filled().things


def test_the_same_thing_in_other_lines_and_words_is_agreed_on() -> None:
    ravi = filled("Ravi", things=[Thing("final", 3, 2, "no OTP"), *filled().things[1:]])
    compared = compare(filled("Asha"), ravi)
    assert compared.differ == []
    assert compared.settled.things[0] == Thing("final", 3, 1, "a password / no OTP")


def test_what_they_dont_agree_on_stays_open_until_the_note_is_deleted(tmp_path: Path) -> None:
    ravi = filled(
        "Ravi", things=[Thing("idea", 3, 1), *filled().things[1:]], places=[], calls=[Called(4, True), Called(6, True)]
    )
    compared = compare(filled("Asha"), ravi)
    assert (compared.things, compared.places, compared.calls) == ((2, 3), (0, 1), (1, 2))
    assert len(compared.differ) == 3
    assert "Asha: final since line 1 (a password). Ravi: idea since line 1." in compared.differ[0]
    path = tmp_path / "settled.xlsx"
    sheet.write(compared.settled, path)
    assert sheet.read(path).to_settle == compared.settled.to_settle

    def settle(book: Workbook) -> None:
        for name, column, row in ((TALK, "I", 4), (HANDS, "E", 2), (CALLS, "F", 3)):
            assert book[name][f"{column}{row}"].value
            book[name][f"{column}{row}"] = None
        book[TALK]["E4"], book[TALK]["F4"] = "final", 1
        book[CALLS]["E3"] = "no"

    settled = sheet.read(changed(path, settle))
    assert settled.to_settle == {}
    assert Thing("final", 3, 1) in settled.things
    assert settled.places == filled().places
    assert settled.calls == filled().calls


def test_copies_of_two_meetings_arent_compared() -> None:
    with pytest.raises(SheetError, match="aren't copies of the same"):
        compare(filled(), filled(meeting="meeting-other"))
