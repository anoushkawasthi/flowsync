"""Show how long people waited for the agent's answers."""

from statistics import median
from typing import Annotated

import typer

from buildberry.voice import timings

STEPS = {
    "understood": "question understood",
    "first_words": "Claude's first words",
    "first_sound": "first sound",
    "answer_sound": "answer begins",
}


def run(
    last: Annotated[int, typer.Option(min=1, help="Only so many answers, the newest ones.")] = 10,
) -> None:
    answers = list(timings.read())[-last:]
    if not answers:
        raise SystemExit("No answer has been spoken yet.")
    print("Seconds after the question was over\n")
    print(f"{'':<20}" + "".join(f"{words:>22}" for words in STEPS.values()))
    for one in answers:
        times = (getattr(one, step) for step in STEPS)
        typed = " typed" if one.typed else ""
        print(f"{one.at.astimezone():%d %b %H:%M:%S}{typed:<5}" + "".join(f"{_seconds(time):>22}" for time in times))
    spoken = [one for one in answers if not one.typed]
    if not spoken:
        return
    print(f"\n{len(spoken)} asked aloud")
    for name, pick in (("half within", median), ("longest", max)):
        times = ([time for one in spoken if (time := getattr(one, step)) is not None] for step in STEPS)
        print(f"{name:<20}" + "".join(f"{_seconds(pick(some) if some else None):>22}" for some in times))


def _seconds(time: float | None) -> str:
    return "-" if time is None else f"{time / 1000:.2f}"
