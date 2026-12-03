"""Make the spreadsheet in which people write what the agent should have understood in a meeting.

Without a meeting it lists them all. With one, it makes the empty spreadsheet. Two people fill in a copy each, on their
own. With their two copies, it shows where they disagree and makes the settled copy. With one copy, it takes that one as
the settled copy, such as after the last rows were settled. `buildberry score` counts with the settled copy.
"""

from datetime import datetime
from pathlib import Path
from typing import Annotated

import typer

from buildberry.hub.store import Store
from buildberry.scores import folder, settle, sheet
from buildberry.scores.halves import WORDS, half_of
from buildberry.scores.held import NotThere, find, open_store, read_held
from buildberry.scores.table import part


def run(
    meeting: Annotated[str | None, typer.Argument(help="Its ID, or a part of its ID or title.")] = None,
    copies: Annotated[list[Path] | None, typer.Argument(help="One or two copies that were filled in.")] = None,
) -> None:
    try:
        store = open_store()
        try:
            _label(store, meeting, copies or [])
        finally:
            store.close()
    except (NotThere, sheet.SheetError) as problem:
        raise SystemExit(str(problem)) from None


def _label(store: Store, meeting: str | None, copies: list[Path]) -> None:
    if meeting is None:
        for one in store.meetings():
            made = "settled" if folder.settled(one.id).exists() else "made" if folder.blank(one.id).exists() else "-"
            print(f"{one.began_at.astimezone():%d %b %Y %H:%M}  {made:<8} {one.id}  {one.title}")
        return
    found = find(store, meeting)
    if len(copies) > 2:
        raise SystemExit("Give it one copy, or the two that are to be compared.")
    if not copies:
        _make(store, found.id)
        return
    forms = [sheet.read(path) for path in copies]
    for form, path in zip(forms, copies, strict=True):
        if form.meeting != found.id:
            raise SystemExit(f"{path.name} is about the meeting {form.meeting}, and not about {found.id}.")
        form.title = found.title
        _tell(form)
    if len(forms) == 1:
        _settle(forms[0])
        return
    compared = settle.compare(*forms)
    print()
    for what, (same, of) in (
        ("what was said", compared.things),
        ("raised hands", compared.places),
        ("calls", compared.calls),
    ):
        print(f"They agree on {what}: {part(same, of)}")
    if compared.differ:
        print("\nWhere they disagree:")
        print("\n".join(f"  {one}" for one in compared.differ))
    print()
    _settle(compared.settled)


def _make(store: Store, meeting: str) -> None:
    path = folder.blank(meeting)
    if path.exists():
        raise SystemExit(f"It's already there: {path}\nTo make it again, move that file away first.")
    held = read_held(store, meeting)
    if held.meeting.length is None:
        raise SystemExit("This meeting is still on. End it first.")
    if not held.lines:
        raise SystemExit("No talk of this meeting is saved. After some weeks, what was said is deleted.")
    form = sheet.empty_form(held)
    sheet.write(form, path)
    print(f"{path}\n{len(form.rows)} lines of talk. This meeting is {WORDS[half_of(meeting)]}.")
    print("Give two people a copy each. When they've filled them in:")
    print(f"  uv run buildberry label {meeting} <first copy> <second copy>")


def _tell(form: sheet.Form) -> None:
    """What was read from a copy, so that a mistake is noticed."""
    kinds = ", ".join(f"{sum(one.kind == kind for one in form.things)} {kind}" for kind in sheet.KINDS)
    calls = sum(bool(call.answer) for call in form.calls)
    print(f"{form.by}: {kinds}, {len(form.places)} for a raised hand, {calls} calls")
    for one in sheet.may_be_one(form):
        print(f"  {one}")


def _settle(form: sheet.Form) -> None:
    path = folder.settled(form.meeting)
    if path.exists():
        before = path.with_name(f"settled until {datetime.now():%Y-%m-%d %H.%M.%S}.xlsx")
        path.rename(before)
        print(f"The settled copy from before is now {before.name}.")
    half_of(form.meeting)
    sheet.write(form, path)
    print(path)
    if form.to_settle:
        print(f"Rows with a note about what's still to settle: {len(form.to_settle)}. When that's done, in any copy:")
        print(f"  uv run buildberry label {form.meeting} <that copy>")
    else:
        print("It's settled. Now: uv run buildberry score")
