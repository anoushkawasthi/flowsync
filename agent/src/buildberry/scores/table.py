"""The tables: what was counted, the pairs it was counted from, and two runs side by side."""

from collections.abc import Callable, Iterable, Iterator

from .count import Numbers
from .folder import ScoresSettings
from .halves import HALVES, WORDS
from .runs import WAYS, Run

NONE = "none"


def part(some: int, of: int) -> str:
    """A count, and the percentage beside it. With nothing to count there's no percentage either."""
    return f"{some} of {of} ({100 * some / of:.0f}%)" if of else NONE


def _seconds(ms: float | None) -> str:
    return NONE if ms is None else f"{ms / 1000:.1f} s"


type Measure = tuple[str, Callable[[Numbers], str]]


def measures(settings: ScoresSettings) -> list[tuple[str, list[Measure]]]:
    """Every row of the table, under its heading."""
    good = settings.good_wait_seconds

    def uncalled(one: Numbers) -> str:
        often = one.uncalled_an_hour
        return f"{one.uncalled}, or {often:.1f} an hour" if often is not None else NONE

    return [
        (
            "Decisions",
            [
                ("found", lambda one: part(one.finals_found, one.finals)),
                ("missed", lambda one: part(one.finals - one.finals_found, one.finals)),
                ("ideas wrongly called final", lambda one: part(one.ideas_called_final, one.ideas)),
                ("called final, and nobody decided it", lambda one: part(one.finals_nobody_made, one.finals_on_board)),
            ],
        ),
        (
            "Jobs",
            [
                ("found", lambda one: part(one.jobs_found, one.jobs)),
                ("on the board, and nobody has to do it", lambda one: part(one.jobs_nobody_has, one.jobs_on_board)),
            ],
        ),
        (
            "Ideas and open questions",
            [
                ("ideas found", lambda one: part(one.ideas_found, one.ideas)),
                ("open questions found", lambda one: part(one.opens_found, one.opens)),
            ],
        ),
        (
            "Raised hands",
            [
                ("right", lambda one: part(one.hands_right, one.hands)),
                ("wrong", lambda one: part(one.hands_wrong, one.hands)),
                ("too early", lambda one: part(one.hands_early, one.hands)),
                ("missed, where one would have helped", lambda one: part(one.places_missed, one.places)),
            ],
        ),
        (
            "Calls",
            [
                (
                    f"answered (good enough: {100 * settings.good_calls:.0f}%)",
                    lambda one: part(one.calls_answered, one.calls),
                ),
                ("missed", lambda one: part(one.calls - one.calls_answered, one.calls)),
                (f"spoke uncalled (good enough: {settings.good_uncalled_an_hour:g} an hour)", uncalled),
            ],
        ),
        (
            "From the question to the answer",
            [
                (
                    f"began within {good:g} s",
                    lambda one: part(sum(wait <= good * 1000 for wait in one.waits), len(one.waits)),
                ),
                ("half of them began within", lambda one: _seconds(one.half_within)),
                ("the longest", lambda one: _seconds(max(one.waits, default=None))),
            ],
        ),
    ]


def scores(run: Run, settings: ScoresSettings) -> Iterator[str]:
    """One run, with the two halves apart."""
    yield f"Run {run.number}, {run.at.astimezone():%d %b %Y %H:%M}: {WAYS[run.way]}"
    yield ""
    columns = [run.numbers(half) for half in HALVES] + [run.numbers()]
    heads = [f"{WORDS[half]} ({_meetings(sum(one.half == half for one in run.meetings))})" for half in HALVES]
    heads.append(f"both ({_meetings(len(run.meetings))})")
    yield from _table(heads, columns, settings)


def compared(old: Run, new: Run, settings: ScoresSettings) -> Iterator[str]:
    """Two runs side by side, with the meetings that are in both of them."""
    both = frozenset(one.meeting for one in old.meetings) & frozenset(one.meeting for one in new.meetings)
    for run in (old, new):
        yield f"Run {run.number}, {run.at.astimezone():%d %b %Y %H:%M}: {WAYS[run.way]}"
        if run.prompts:
            yield f"  {', '.join(run.prompts)}"
        if left := [one.title for one in run.meetings if one.meeting not in both]:
            yield f"  Not compared, because it's only in this run: {', '.join(left)}"
    if not both:
        yield "\nNo meeting is in both runs, so there's nothing to compare."
        return
    for half in HALVES:
        some = [one for one in new.meetings if one.half == half and one.meeting in both]
        yield f"\n{WORDS[half].capitalize()}: {_meetings(len(some))}"
        if some:
            columns = [run.numbers(half, both) for run in (old, new)]
            yield from _table([f"run {old.number}", f"run {new.number}"], columns, settings, changes=True)


def pairs(run: Run) -> Iterator[str]:
    """Every label beside what the agent made of it."""
    for half in HALVES:
        for one in run.meetings:
            if one.half != half:
                continue
            yield f"\n{one.title} ({WORDS[half]})"
            if half == "aside":
                yield "Don't change a prompt or a setting because of these."
            for pair in one.pairs:
                yield f"\n  {pair.part}{f', {pair.where}' if pair.where else ''}: {pair.verdict}"
                yield f"    people: {pair.right}"
                yield f"    agent:  {pair.agent}"


def _table(heads: list[str], columns: list[Numbers], settings: ScoresSettings, changes: bool = False) -> Iterator[str]:
    rows: list[tuple[str, list[str]]] = []
    for title, some in measures(settings):
        rows.append((title, []))
        rows += [(f"  {name}", [show(column) for column in columns]) for name, show in some]
    width = max(len(name) for name, _ in rows)
    widths = [max(len(head), *(len(cells[at]) for _, cells in rows if cells)) for at, head in enumerate(heads)]
    yield _line("", heads, width, widths)
    for name, cells in rows:
        changed = "  <- changed" if changes and len(set(cells)) > 1 else ""
        yield _line(name, cells, width, widths) + changed


def _line(name: str, cells: Iterable[str], width: int, widths: list[int]) -> str:
    some = "".join(f"  {cell:>{wide}}" for cell, wide in zip(cells, widths, strict=False))
    return f"{name:<{width}}{some}".rstrip()


def _meetings(number: int) -> str:
    return f"{number or 'no'} meeting{'' if number == 1 else 's'}"
