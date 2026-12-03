"""Count how often the agent was right in the meetings that people have labelled.

It counts what really happened, from what was saved while the meeting was held. That's free. With `--replay` it plays
the talk through the program as it is now and counts that. A replay calls Claude, so it first says what it will cost and
asks. Every run is saved, and two of them can be compared.
"""

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

import typer

from buildberry.claude import Claude
from buildberry.claude.options import ClaudeSettings
from buildberry.hub.store import Store
from buildberry.scores import again, folder, runs, sheet, table
from buildberry.scores.count import count
from buildberry.scores.folder import ScoresSettings, scores_settings
from buildberry.scores.halves import half_of
from buildberry.scores.held import Held, NotThere, find, open_store, read_held
from buildberry.settings import load


@dataclass
class _Labelled:
    held: Held
    form: sheet.Form


def run(
    meetings: Annotated[list[str] | None, typer.Argument(help="Only these. Otherwise all that are settled.")] = None,
    replay: Annotated[bool, typer.Option("--replay", help="Play them through the program as it is now.")] = False,
    compare: Annotated[tuple[int, int] | None, typer.Option(help="The numbers of two saved runs.")] = None,
    pairs: Annotated[bool, typer.Option(help="Also print every label beside what the agent made of it.")] = True,
) -> None:
    settings = scores_settings()
    try:
        if compare:
            old, new = (runs.read(number) for number in compare)
            print("\n".join(table.compared(old, new, settings)))
            return
        store = open_store()
        try:
            some = _read(store, meetings or [], settings)
            done = asyncio.run(_replay(store, some, settings)) if replay else _as_held(some, settings)
        finally:
            store.close()
    except (NotThere, runs.NoRun) as problem:
        raise SystemExit(str(problem)) from None
    runs.save(done)
    if pairs:
        print("\n".join(table.pairs(done)) + "\n")
    print("\n".join(table.scores(done, settings)))
    print(f"\nThis run cost {f'${done.usd:.2f}' if done.usd else 'nothing'}.")
    if done.number > 1:
        print(f"To compare it with an earlier one: uv run buildberry score --compare {done.number - 1} {done.number}")


def _read(store: Store, words: list[str], settings: ScoresSettings) -> list[_Labelled]:
    """Every meeting that can be counted. The others are named, with what's wrong."""
    names = [find(store, one).id for one in words] or folder.labelled()
    if not names:
        raise SystemExit("No meeting has a settled copy yet. To begin with one: uv run buildberry label")
    some = []
    for name in dict.fromkeys(names):
        try:
            if not folder.settled(name).exists():
                raise sheet.SheetError(f"It has no settled copy yet. To make one: uv run buildberry label {name}")
            one = _Labelled(read_held(store, name), sheet.read(folder.settled(name)))
            count(one.held, one.form, settings)
        except (NotThere, sheet.SheetError) as problem:
            print(f"Left out: {name}\n  {problem}\n")
        else:
            some.append(one)
    if not some:
        raise SystemExit("So there's nothing to count.")
    return some


def _scored(held: Held, form: sheet.Form, settings: ScoresSettings) -> runs.ScoredMeeting:
    counted = count(held, form, settings)
    return runs.ScoredMeeting(
        meeting=held.meeting.id,
        title=held.meeting.title,
        half=half_of(held.meeting.id),
        numbers=counted.numbers,
        pairs=counted.pairs,
    )


def _as_held(some: list[_Labelled], settings: ScoresSettings) -> runs.Run:
    scored = tuple(_scored(one.held, one.form, settings) for one in some)
    return runs.Run(number=runs.next_number(), at=datetime.now(UTC), way="held", usd=0, meetings=scored)


async def _replay(store: Store, some: list[_Labelled], settings: ScoresSettings) -> runs.Run:
    about = sum(again.estimate(one.held, settings) for one in some)
    most = about * settings.most_over_estimate
    how = load("claude", ClaudeSettings)
    bill = again.Bill(most, how.tries)
    async with Claude(how, on_trace=bill.add) as claude:
        money = claude.counter.money()
        print(f"A replay of {len(some)} meeting{'' if len(some) == 1 else 's'} costs about ${about:.2f}.")
        print(f"It stops at ${most:.2f}. Of the ${money.limit_usd:g} for {money.use}, ${money.left_usd:.2f} is left.")
        if money.left_usd < most and not how.offline:
            raise SystemExit("That isn't enough for it, so nothing was started.")
        if not typer.confirm("Start it?"):
            raise SystemExit("Nothing was started, and it cost nothing.")
        scored = []
        for one in some:
            print(f"Playing {one.held.meeting.title} …", flush=True)
            before = again.decided_before(store, one.held)
            try:
                now = await again.play(claude, bill, one.held, one.form, before, settings)
            except again.Stopped as problem:
                print(f"Stopped: {problem}\n")
                break
            scored.append(_scored(now, one.form, settings))
    if not scored:
        raise SystemExit(f"No replay got to its end, so nothing is counted. It cost ${bill.usd:.2f}.")
    return runs.Run(
        number=runs.next_number(),
        at=datetime.now(UTC),
        way="again",
        usd=bill.usd,
        prompts=tuple(sorted(bill.prompts)),
        meetings=tuple(scored),
    )
