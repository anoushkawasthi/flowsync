"""Compares what two people filled in, and makes one settled copy for them to finish together."""

from dataclasses import dataclass, field, replace

from .match import pairs
from .sheet import CALLS, HANDS, TALK, Called, Form, Place, SheetError, Thing


@dataclass
class Compared:
    """What came of two copies."""

    settled: Form
    differ: list[str] = field(default_factory=list)
    """Each thing they don't agree on, to print."""
    things: tuple[int, int] = (0, 0)
    """How many things both have and call the same, of all that at least one of them has."""
    places: tuple[int, int] = (0, 0)
    calls: tuple[int, int] = (0, 0)


def compare(one: Form, other: Form) -> Compared:
    if one.meeting != other.meeting or [row.id for row in one.rows] != [row.id for row in other.rows]:
        raise SheetError("These two aren't copies of the same spreadsheet.")
    for form in (one, other):
        if form.to_settle:
            raise SheetError(f"The copy of {form.by} has notes about what's still to settle, so it isn't a first copy.")
    if one.by == other.by:
        one, other = replace(one, by=f"{one.by} (first)"), replace(other, by=f"{other.by} (second)")
    compared = Compared(Form(one.meeting, one.title, one.rows, by=f"{one.by} and {other.by}"))
    _things(one, other, compared)
    _places(one, other, compared)
    _calls(one, other, compared)
    return compared


def _things(one: Form, other: Form, compared: Compared) -> None:
    mine, yours = [thing.lines for thing in one.things], [thing.lines for thing in other.things]
    same = pairs(mine, yours, lambda a, b: one.things[a].kind == other.things[b].kind)
    rest = pairs(mine, yours, lambda a, b: a not in same and b not in same.values())
    settled, notes = compared.settled, dict[int, list[str]]()
    for a, b in same.items():
        _put(settled, _both(one.things[a], other.things[b]))
    for a, thing in enumerate(one.things):
        if a in rest:
            notes.setdefault(max(thing.line, other.things[rest[a]].line), []).append(
                f"{one.by}: {_said(thing)}. {other.by}: {_said(other.things[rest[a]])}."
            )
        elif a not in same:
            notes.setdefault(thing.line, []).append(f"{one.by}: {_said(thing)}. {other.by}: nothing.")
    for b, thing in enumerate(other.things):
        if b not in same.values() and b not in rest.values():
            notes.setdefault(thing.line, []).append(f"{one.by}: nothing. {other.by}: {_said(thing)}.")
    for line in sorted(notes):
        settled.to_settle[TALK, line] = " ".join(notes[line])
        compared.differ.append(f"Line {line}, “{_short(one.text(line))}”: {settled.to_settle[TALK, line]}")
    compared.things = len(same), len(mine) + len(yours) - len(same) - len(rest)


def _both(one: Thing, other: Thing) -> Thing:
    """One thing that both have. It's as long as both together."""
    return Thing(
        one.kind,
        max(one.line, other.line),
        min(one.since, other.since),
        " / ".join(dict.fromkeys(filter(None, (one.words, other.words)))),
    )


def _put(form: Form, thing: Thing) -> None:
    """A row has room for two things. A third one goes to the row before, where the talk was about it too."""
    line = thing.line
    while sum(other.line == line for other in form.things) == 2 and line > thing.since:
        line -= 1
    form.things.append(replace(thing, line=line))


def _said(thing: Thing) -> str:
    since = f" since line {thing.since}" if thing.since != thing.line else ""
    return f"{thing.kind}{since}" + (f" ({thing.words})" if thing.words else "")


def _places(one: Form, other: Form, compared: Compared) -> None:
    settled = compared.settled
    same = pairs([place.lines for place in one.places], [place.lines for place in other.places], near=1)
    agreed = 0
    for a, mine in enumerate(one.places):
        note = f"Only {one.by} has this."
        if a in same:
            yours = other.places[same[a]]
            note = ""
            if mine.noticed != yours.noticed:
                note = f"{(one if mine.noticed else other).by} says the team noticed by itself."
            words = " / ".join(dict.fromkeys(filter(None, (mine.words, yours.words))))
            mine = Place(min(mine.since, yours.since), max(mine.after, yours.after), mine.noticed, words)
        agreed += not note
        _open_place(compared, mine, note)
    for b, yours in enumerate(other.places):
        if b not in same.values():
            _open_place(compared, yours, f"Only {other.by} has this.")
    compared.places = agreed, len(settled.places)


def _open_place(compared: Compared, place: Place, note: str) -> None:
    settled = compared.settled
    if note:
        settled.to_settle[HANDS, len(settled.places)] = f"{note} Empty the row if a hand wouldn't have helped."
        compared.differ.append(f"A raised hand after line {place.after} ({place.words or 'no words'}): {note}")
    settled.places.append(place)


def _calls(one: Form, other: Form, compared: Compared) -> None:
    mine = {call.line: call.answer for call in one.calls}
    yours = {call.line: call.answer for call in other.calls}
    agreed = 0
    for line in sorted({*mine, *yours}):
        # A row that only one of them added and said no to is what the other one has too: no call.
        a, b = mine.get(line) or False, yours.get(line) or False
        agreed += a == b
        if a != b:
            note = f"Only {(one if a else other).by} says it should have answered."
            compared.settled.to_settle[CALLS, line] = note
            compared.differ.append(f"A call in line {line}, “{_short(one.text(line))}”: {note}")
        compared.settled.calls.append(Called(line, a if a == b else None))
    compared.calls = agreed, len(compared.settled.calls)


def _short(text: str, most: int = 60) -> str:
    return text if len(text) <= most else f"{text[: most - 1].rstrip()}…"
