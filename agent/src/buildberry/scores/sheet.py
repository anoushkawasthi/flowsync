"""The spreadsheet a person fills in after a meeting: what the agent should have understood.

It's for somebody who was in the meeting and has never seen the program. It doesn't show what the agent did, because
that would sway them. It opens in Excel, LibreOffice and Google Sheets.

`Form` is everything in it. The same form is written as an empty spreadsheet, as a filled-in one, and as the settled
copy of two, which has notes beside the rows that people still have to talk about.
"""

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from zipfile import BadZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.cell import Cell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.worksheet import Worksheet

from ..brand import brand
from ..called.calls import called_settings
from .held import Held, Kind

KINDS: tuple[Kind, ...] = ("final", "idea", "open", "job")
CHOICES = (*KINDS, "nothing")

LINE, TIME, WHO, SAID = "Line", "Time", "Who", "What was said"
WHAT, SINCE, WORDS, ALSO = "What is it?", "Talk about it began in line", "In a few words", "Also in this line"
ABOUT, BEGAN, AFTER, NOTICED = (
    "What was it about?",
    "Talk about it began in line",
    "A hand would have helped after line",
    "Did the team notice by itself?",
)
CALLED = "Should it have answered?"
SETTLE = "To settle"
ID = "ID"

HOW, TALK, HANDS, CALLS = "How to fill it in", "Talk", "Raised hand", "Calls"
NAME = "Your name"
EMPTY_ROWS = 20

HEAD = PatternFill("solid", fgColor="1F2937")
TO_FILL = PatternFill("solid", fgColor="FFF7D6")
TO_SETTLE = PatternFill("solid", fgColor="FBC99B")


class SheetError(Exception):
    """A spreadsheet that can't be used. The message says what to change, and where."""


@dataclass(frozen=True)
class Row:
    """One line of talk."""

    number: int
    id: str
    time: str
    who: str
    text: str


@dataclass(frozen=True)
class Thing:
    """Something that was said and that belongs on the board."""

    kind: Kind
    line: int
    """Where it became clear."""
    since: int
    """Where the talk about it began."""
    words: str = ""

    @property
    def lines(self) -> frozenset[int]:
        return frozenset(range(self.since, self.line + 1))


@dataclass(frozen=True)
class Place:
    """Where a raised hand would have helped."""

    since: int
    after: int
    noticed: bool
    """The team noticed by itself, so no hand was needed."""
    words: str = ""

    @property
    def lines(self) -> frozenset[int]:
        return frozenset(range(self.since, self.after + 1))


@dataclass(frozen=True)
class Called:
    """A line in which somebody spoke to the agent, or only of it."""

    line: int
    answer: bool | None
    """Whether it should have answered. None if nobody has filled it in."""


@dataclass
class Form:
    meeting: str
    title: str
    rows: list[Row]
    things: list[Thing] = field(default_factory=list)
    places: list[Place] = field(default_factory=list)
    calls: list[Called] = field(default_factory=list)
    by: str = ""
    to_settle: dict[tuple[str, int], str] = field(default_factory=dict)
    """What two people haven't agreed on: the sheet, and the line or the number of the place in `places`."""

    def text(self, line: int) -> str:
        return next((row.text for row in self.rows if row.number == line), "")


def empty_form(held: Held) -> Form:
    """The spreadsheet of a meeting, with every line in which the agent's name comes up."""
    rows = [
        Row(number, line.id, clock(line.start), held.who(line), line.text)
        for number, line in enumerate(held.lines, start=1)
    ]
    names = "|".join(map(re.escape, (brand().agent.name, *called_settings().misheard)))
    calls = [Called(row.number, None) for row in rows if re.search(rf"(?<!\w)(?:{names})(?!\w)", row.text, re.I)]
    return Form(held.meeting.id, held.meeting.title, rows, calls=calls)


def clock(ms: int) -> str:
    minutes, seconds = divmod(ms // 1000, 60)
    return f"{minutes // 60}:{minutes % 60:02}:{seconds:02}" if minutes >= 60 else f"{minutes}:{seconds:02}"


# Writing


def explanation() -> list[tuple[str, ...]]:
    """The first sheet, one tuple for each row."""
    agent = brand().agent.name
    return [
        (f"What should {agent} have understood?",),
        ("Fill this in from what was said, as you remember the meeting. Don't look at the board while you do it.",),
        ("It takes about half an hour. Two people do it on their own, each in a copy of this file.",),
        (),
        (NAME, ""),
        (),
        (f"1. The sheet “{TALK}”",),
        ("Read the talk. When something becomes clear, choose what it is, in that line:",),
        ("final", "The team settled it. Nobody has to decide it again."),
        ("idea", "Somebody suggested it, and it wasn't settled."),
        ("open", "A question that still had no answer when the meeting was over."),
        ("job", "Something that somebody has to do."),
        ("nothing", "None of these. You can also leave the cell empty: most lines stay empty."),
        ("Choose only once for each thing, however long people talked about it.",),
        (f"In “{SINCE}”, write the line where they began to talk about it. Leave it empty if it's one line.",),
        (f"If one line holds two things, choose the second one in “{ALSO}”.",),
        (),
        ("An example",),
        (LINE, WHO, SAID, WHAT, SINCE, WORDS),
        ("12", "Asha", "Login ke liye kya karein? Password ya OTP?", "", "", ""),
        ("13", "Ravi", "OTP mein SMS ka kharcha hai.", "", "", ""),
        ("14", "Asha", "Theek hai, toh password hi. Pakka.", "final", "12", "login with a password"),
        ("15", "Ravi", "Main login page bana dunga, Friday tak.", "job", "", "Ravi makes the login page"),
        (),
        (f"2. The sheet “{HANDS}”",),
        (f"{agent} raises its hand when the talk goes against something the team decided before, or when something",),
        ("important is left open. Write a row for each time that would have helped. Often there's none.",),
        (),
        (f"3. The sheet “{CALLS}”",),
        (f"It lists every line with {agent}'s name. Choose “yes” if it should have answered or done something.",),
        ("Choose “no” if people only talked about it, thanked it or told it to stop.",),
        ("If one question took several lines, choose “yes” once.",),
        ("Add a row for each time somebody asked it something without its name.",),
    ]


def write(form: Form, path: Path) -> None:
    """Write it all. Whatever was at this path is replaced."""
    book = Workbook()
    _write_explanation(book.worksheets[0], form)
    _write_talk(book.create_sheet(TALK), form)
    _write_hands(book.create_sheet(HANDS), form)
    _write_calls(book.create_sheet(CALLS), form)
    book.save(path)


def _write_explanation(sheet: Worksheet, form: Form) -> None:
    sheet.title = HOW
    sheet.sheet_view.showGridLines = False
    rows = explanation()
    if form.to_settle:
        rows[1:3] = [
            ("This is made from two copies. What both chose is filled in. The rows they didn't agree on are open.",),
            (f"Each has a note in “{SETTLE}”. Talk about it, make the row right, and then delete the note.",),
        ]
    rows.insert(1, (f"Meeting: {form.title}",))
    in_example = False
    for number, row in enumerate(rows, start=1):
        in_example = bool(row) and (row[0] == LINE or in_example)
        for column, value in enumerate(row, start=1):
            cell = _put(sheet, number, column, value)
            if in_example:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
                if row[0] == LINE:
                    _as_head(cell)
                elif column > 3:
                    cell.fill = TO_FILL
        if row and (number == 1 or re.match(r"\d\. |An example", row[0]) or len(row) == 2):
            sheet.cell(number, 1).font = Font(bold=True, size=14 if number == 1 else 11)
        if row and row[0] == NAME:
            cell = _put(sheet, number, 2, form.by)
            cell.fill = TO_FILL
    _widths(sheet, (14, 26, 46, 14, 16, 30))


def _write_talk(sheet: Worksheet, form: Form) -> None:
    heads = [LINE, TIME, WHO, SAID, WHAT, SINCE, WORDS, ALSO, *([SETTLE] if form.to_settle else []), ID]
    _head(sheet, heads, (6, 8, 12, 70, 12, 14, 34, 12, *([60] if form.to_settle else []), 10))
    here: dict[int, list[Thing]] = {}
    for thing in form.things:
        here.setdefault(thing.line, []).append(thing)
    for at, row in enumerate(form.rows, start=2):
        first, also = [*here.get(row.number, ()), None, None][:2]
        since = first.since if first and first.since != row.number else None
        filled = [first and first.kind, since, (first and first.words) or None, also and also.kind]
        note = [form.to_settle.get((TALK, row.number))] if form.to_settle else []
        _row(sheet, at, [row.number, row.time, row.who, row.text, *filled, *note, row.id], fill=range(5, 9))
    last = len(form.rows) + 1
    _list(sheet, CHOICES, f"E2:E{last}", f"H2:H{last}")
    _whole_number(sheet, f"F2:F{last}", len(form.rows))
    # The line's ID goes along when somebody sorts the rows. The meeting's is above them.
    _put(sheet, 1, len(heads), f"{ID} {form.meeting}")
    sheet.column_dimensions[get_column_letter(len(heads))].hidden = True


def _write_hands(sheet: Worksheet, form: Form) -> None:
    settle = [SETTLE] if form.to_settle else []
    _head(sheet, [ABOUT, BEGAN, AFTER, NOTICED, *settle], (60, 16, 22, 18, *([60] if settle else [])))
    for at in range(EMPTY_ROWS + len(form.places)):
        place = form.places[at] if at < len(form.places) else None
        filled: list[Any] = [None] * 4
        if place:
            filled = [place.words or None, place.since, place.after, "yes" if place.noticed else "no"]
        _row(sheet, at + 2, [*filled, *([form.to_settle.get((HANDS, at))] if settle else [])], fill=range(1, 5))
    last = EMPTY_ROWS + len(form.places) + 1
    _whole_number(sheet, f"B2:C{last}", len(form.rows))
    _list(sheet, ("yes", "no"), f"D2:D{last}")


def _write_calls(sheet: Worksheet, form: Form) -> None:
    settle = [SETTLE] if form.to_settle else []
    _head(sheet, [LINE, TIME, WHO, SAID, CALLED, *settle], (8, 8, 12, 70, 16, *([60] if settle else [])))
    rows = {row.number: row for row in form.rows}
    for at, call in enumerate(form.calls, start=2):
        row = rows[call.line]
        answer = None if call.answer is None else "yes" if call.answer else "no"
        note = [form.to_settle.get((CALLS, call.line))] if settle else []
        _row(sheet, at, [row.number, row.time, row.who, row.text, answer, *note], fill=range(5, 6))
    first, last = len(form.calls) + 2, len(form.calls) + EMPTY_ROWS + 1
    for at in range(first, last + 1):
        _row(sheet, at, [None] * 5, fill=(1, 5))
    _whole_number(sheet, f"A{first}:A{last}", len(form.rows))
    _list(sheet, ("yes", "no"), f"E2:E{last}")


def _head(sheet: Worksheet, heads: list[str], widths: tuple[int, ...]) -> None:
    for column, text in enumerate(heads, start=1):
        _as_head(_put(sheet, 1, column, text))
    _widths(sheet, widths)
    sheet.freeze_panes = "A2"


def _as_head(cell: Cell) -> None:
    cell.font, cell.fill = Font(bold=True, color="FFFFFF"), HEAD
    cell.alignment = Alignment(wrap_text=True, vertical="center")


def _widths(sheet: Worksheet, widths: tuple[int, ...]) -> None:
    for column, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(column)].width = width


def _row(sheet: Worksheet, at: int, values: list[Any], fill: Iterable[int]) -> None:
    for column, value in enumerate(values, start=1):
        cell = _put(sheet, at, column, value)
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        if column in fill:
            cell.fill = TO_FILL
        if value and sheet.cell(1, column).value == SETTLE:
            cell.fill = TO_SETTLE


def _put(sheet: Worksheet, row: int, column: int, value: Any) -> Cell:
    cell = sheet.cell(row, column)
    assert isinstance(cell, Cell)
    cell.value = value
    if isinstance(value, str):
        cell.data_type = "s"  # what people say is never a formula
    return cell


def _list(sheet: Worksheet, choices: tuple[str, ...], *cells: str) -> None:
    rule = DataValidation(type="list", formula1=f'"{",".join(choices)}"', allow_blank=True, showErrorMessage=True)
    rule.error = f"Choose one of these: {', '.join(choices)}."
    _add(sheet, rule, cells)


def _whole_number(sheet: Worksheet, cells: str, most: int) -> None:
    rule = DataValidation(
        type="whole", operator="between", formula1="1", formula2=str(most), allow_blank=True, showErrorMessage=True
    )
    rule.error = f"Write the number of a line, from 1 to {most}."
    _add(sheet, rule, (cells,))


def _add(sheet: Worksheet, rule: DataValidation, cells: tuple[str, ...]) -> None:
    for some in cells:
        rule.add(some)
    sheet.add_data_validation(rule)


# Reading


class _Table:
    """One sheet, read by the words above its columns, so it doesn't matter if somebody moved or added one."""

    def __init__(self, book: Workbook, name: str, path: Path) -> None:
        if name not in book.sheetnames:
            raise SheetError(f"{path.name} has no sheet “{name}”. Is it a copy of the spreadsheet from `label`?")
        self.name = name
        self._sheet = book[name]
        heads = [str(cell.value or "").strip() for cell in self._sheet[1]]
        self.columns = {head.split(" ")[0] if head.startswith(f"{ID} ") else head: at for at, head in enumerate(heads)}
        self.meeting = next((head.removeprefix(f"{ID} ") for head in heads if head.startswith(f"{ID} ")), "")
        self._path = path
        self.wrong: list[str] = []

    def rows(self) -> Iterator["_Cells"]:
        for number, cells in enumerate(self._sheet.iter_rows(min_row=2, values_only=True), start=2):
            if any(value not in (None, "") for value in cells):
                yield _Cells(self, number, cells)

    def column(self, name: str) -> int:
        if name not in self.columns:
            raise SheetError(f"The sheet “{self.name}” in {self._path.name} has no column “{name}” any more.")
        return self.columns[name]


@dataclass(frozen=True)
class _Cells:
    table: _Table
    number: int
    values: tuple[Any, ...]

    def text(self, column: str) -> str:
        value = self.values[self.table.column(column)]
        return "" if value is None else str(value).strip()

    def note(self) -> str:
        return self.text(SETTLE) if SETTLE in self.table.columns else ""

    def line(self, column: str, most: int) -> int | None:
        """The number of a line. It can come as 4, as 4.0 or as the text "4"."""
        text = self.text(column)
        if not text:
            return None
        if not re.fullmatch(r"\d+(\.0+)?", text) or not 1 <= int(float(text)) <= most:
            self.wrong(f"“{text}” in “{column}” isn't the number of a line")
            return None
        return int(float(text))

    def choice(self, column: str, choices: tuple[str, ...]) -> str:
        text = self.text(column).lower()
        if text and text not in choices:
            self.wrong(f"“{text}” in “{column}” isn't one of {', '.join(choices)}")
            return ""
        return text

    def wrong(self, what: str) -> None:
        self.table.wrong.append(f"{self.table.name}, row {self.number}: {what}.")


def read(path: Path) -> Form:
    """What somebody filled in. If something can't be meant like that, the error names every place."""
    try:
        book = load_workbook(path, data_only=True)
    except FileNotFoundError:
        raise SheetError(f"There's no file {path}.") from None
    except (InvalidFileException, BadZipFile, KeyError, OSError):
        raise SheetError(f"{path} can't be read. It has to be an Excel file, with a name that ends in .xlsx.") from None
    talk, hands, calls = (_Table(book, name, path) for name in (TALK, HANDS, CALLS))
    form = Form(talk.meeting, "", [], by=_by(book) or path.stem)
    _read_talk(talk, form)
    _read_hands(hands, form)
    _read_calls(calls, form)
    if wrong := [*talk.wrong, *hands.wrong, *calls.wrong]:
        raise SheetError(f"{path.name} can't be used yet:\n" + "\n".join(f"  {one}" for one in wrong))
    return form


def _by(book: Workbook) -> str:
    for row in book[HOW].iter_rows(values_only=True) if HOW in book.sheetnames else ():
        if row and row[0] == NAME:
            return next((str(value).strip() for value in row[1:] if value), "")
    return ""


def _read_talk(table: _Table, form: Form) -> None:
    rows = [row for row in table.rows() if row.text(ID)]
    if not rows or not table.meeting:
        raise SheetError("The sheet “Talk” has lost its hidden column, so nobody can tell which meeting it's about.")
    most = len(rows)
    for row in rows:
        number = row.line(LINE, most)
        if number is None:
            row.wrong("the number of the line is gone")
            continue
        form.rows.append(Row(number, row.text(ID), row.text(TIME), row.text(WHO), row.text(SAID)))
        if row.note():
            form.to_settle[TALK, number] = row.note()
        since = row.line(SINCE, most)
        if since is not None and since > number:
            row.wrong(f"the talk can't have begun in line {since}, which comes later")
            continue
        what, also = row.choice(WHAT, CHOICES), row.choice(ALSO, CHOICES)
        if since is not None and what not in KINDS and not row.note():
            row.wrong(f"choose what it is in “{WHAT}”, or empty “{SINCE}”")
        for kind in KINDS:
            if what == kind:
                form.things.append(Thing(kind, number, since or number, row.text(WORDS)))
        for kind in KINDS:
            if also == kind:
                form.things.append(Thing(kind, number, number))
    form.rows.sort(key=lambda row: row.number)
    form.things.sort(key=lambda thing: thing.line)


def _read_hands(table: _Table, form: Form) -> None:
    for row in table.rows():
        if row.note():
            form.to_settle[HANDS, len(form.places)] = row.note()
        elif not any(row.text(column) for column in (ABOUT, BEGAN, AFTER, NOTICED)):
            continue
        since, after = row.line(BEGAN, len(form.rows)), row.line(AFTER, len(form.rows))
        noticed = row.choice(NOTICED, ("yes", "no"))
        if since is None and after is None:
            row.wrong(f"write a line in “{AFTER}”")
            continue
        since, after = since or after or 0, after or since or 0
        if since > after:
            row.wrong(f"the talk can't have begun in line {since}, after line {after}")
            continue
        form.places.append(Place(since, after, noticed == "yes", row.text(ABOUT)))


def _read_calls(table: _Table, form: Form) -> None:
    for row in table.rows():
        line, answer = row.line(LINE, len(form.rows)), row.choice(CALLED, ("yes", "no"))
        if line is None:
            row.wrong("write the number of the line")
            continue
        if any(call.line == line for call in form.calls):
            row.wrong(f"line {line} is there twice")
            continue
        if row.note():
            form.to_settle[CALLS, line] = row.note()
        elif not answer:
            row.wrong("choose yes or no")
        form.calls.append(Called(line, answer == "yes" if answer else None))
    form.calls.sort(key=lambda call: call.line)


def may_be_one(form: Form) -> list[str]:
    """Lines one after the other with the same choice, which may be one thing that was marked twice."""
    found = []
    for one, next_one in zip(form.things, form.things[1:], strict=False):
        if one.kind == next_one.kind and one.line + 1 == next_one.line == next_one.since:
            found.append(
                f"Lines {one.line} and {next_one.line} are both “{one.kind}”, so they count as two things. If it's "
                f"one, choose it only in line {next_one.line}, and write {one.since} in “{SINCE}”."
            )
    return found
