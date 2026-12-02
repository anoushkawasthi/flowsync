"""Play a recording to both speech services and print how well each one hears it.

    uv run buildberry compare-hearing ../contracts/samples/dialogue/not_corrected.ogg

It takes as long as the recording does, and it costs money: the recording is sent to each service once.

The program has to know what was really said. For the test dialogue it does. For another recording, put the text next to
it, in a file with the same name and `.txt` at the end, with the speaker's name before each line:

    Asha: Sessions Postgres mein, Redis nahi.

The delays of such a recording are counted from the service's own times, so compare them only roughly.

A recording and its text are private. Keep them in the folder `recordings` of the data folder, and never in the repo.
"""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Annotated

import typer

from buildberry.contracts.events import ServiceHealth
from buildberry.hearing.choose import SERVICES, Name, service
from buildberry.hearing.dialogue import dialogue, spoken, version_of
from buildberry.hearing.sarvam import RUPEES_A_MINUTE
from buildberry.hearing.score import Said, Score, Update, score
from buildberry.hearing.soniox import DOLLARS_AN_HOUR
from buildberry.hearing.words import hearing_settings, special_words
from buildberry.settings import SettingsError
from buildberry.sound.clock import Piece
from buildberry.sound.recording import NotSound, Recording


def run(
    recording: Annotated[Path, typer.Argument(help="The sound file.")],
    only: Annotated[str | None, typer.Option(help="Only this service: soniox or sarvam.")] = None,
    text: Annotated[bool, typer.Option("--text", help="Also print what was heard.")] = False,
) -> None:
    names = [name for name in SERVICES if only in (None, name)]
    if not names:
        raise SystemExit(f"There's no service {only}. There are {' and '.join(SERVICES)}.")
    try:
        said, typed = _said(recording)
        words = special_words(typed, hearing_settings().words)
        heard = asyncio.run(_hear(recording, names, words))
    except (NotSound, SettingsError) as problem:
        raise SystemExit(str(problem)) from None
    for name in names:
        updates, length = heard[name]
        _print(name, score(said, words, updates), length)
        if text:
            for update in updates:
                if update.line.settled:
                    print(f"    {update.line.start / 1000:6.1f}  {update.line.speaker or ''}  {update.line.text}")


def _said(recording: Path) -> tuple[list[Said], tuple[str, ...]]:
    """What was really said, and the people and words that were typed when the meeting began."""
    if version := version_of(recording):
        known = dialogue(version)
        times = spoken(version).times
        said = [Said(line.speaker, line.text, times[line.id]) for line in known.lines]
        return said, (*known.people, *known.words)
    path = recording.with_suffix(".txt")
    try:
        lines = [line.partition(":") for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    except FileNotFoundError:
        raise SystemExit(f"What was said has to be in {path}, such as `Asha: Sessions Postgres mein.`") from None
    said = [Said(speaker.strip(), text.strip()) for speaker, _, text in lines]
    return said, tuple(dict.fromkeys(one.speaker for one in said))


async def _hear(path: Path, names: list[Name], words: tuple[str, ...]) -> dict[Name, tuple[list[Update], int]]:
    """What each service heard, and how much sound it was sent in milliseconds."""

    async def one(name: Name) -> tuple[list[Update], int]:
        now = asyncio.get_running_loop().time
        length = 0

        def tell(health: ServiceHealth) -> None:
            if health.note:
                print(health.note)

        async def pieces() -> AsyncIterator[Piece]:
            nonlocal length
            async for piece in Recording(path).pieces():
                length = piece.end
                yield piece

        hearing = service(name, words, tell)
        began = now()
        updates = [Update(round((now() - began) * 1000), line) async for line in hearing.hear(pieces())]
        return updates, length

    return dict(zip(names, await asyncio.gather(*map(one, names)), strict=True))


def _print(name: Name, result: Score, length: int) -> None:
    minutes = length / 60_000
    cost = (
        f"${minutes / 60 * DOLLARS_AN_HOUR:.4f}, and ${DOLLARS_AN_HOUR:.2f} for an hour"
        if name == "soniox"
        else f"₹{minutes * RUPEES_A_MINUTE:.2f}, and ₹{60 * RUPEES_A_MINUTE:.2f} for an hour, without tax"
    )
    print(f"\n{SERVICES[name].name}, {minutes:.1f} minutes")
    print(f"  All words right        {result.all_words}")
    print(f"  Technical words right  {result.technical}")
    print(f'  Words like "nahi"      {result.turning}')
    print(f"  Speakers right         {result.speakers or 'it can’t tell voices apart'}")
    print(f"  A word is shown after  {result.shown}")
    print(f"  A line is settled after {result.settled}")
    print(f"  Cost                   {cost}")
