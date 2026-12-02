"""Plays the sample meeting, as if the other parts of the program had heard and worked it out.

It publishes what they would publish, and the hub does its own share: it makes the steps, the suggestion and the
records. Nothing is sent to any paid service.
"""

import asyncio
import json
import uuid
from collections.abc import Iterator
from itertools import groupby
from typing import Any

from pydantic import TypeAdapter

from ..bus import Bus
from ..contracts.base import Pattern
from ..contracts.decision import DecisionRecord
from ..contracts.events import (
    AgentChanged,
    AnswerGiven,
    AnswerSuggestion,
    Feature,
    FinalQuestionAsked,
    FromPage,
    HandDown,
    HandUp,
    Health,
    Heard,
    Meeting,
    Speakers,
    StepMade,
    Suggestion,
    SuggestionMade,
    ToPage,
)
from ..contracts.inside import RecordWritten, SoundReached, StepsProposed
from ..contracts.steps import Author, ChangeCard
from ..places import CONTRACTS

SAMPLE = CONTRACTS / "samples" / "meeting"
FEATURES: tuple[Feature, ...] = ("final_question",)


def _read(name: str) -> Any:
    return json.loads((SAMPLE / name).read_text(encoding="utf-8"))


def messages() -> Iterator[tuple[int, Pattern]]:
    """What to publish, and when in the meeting's sound."""
    meeting = Meeting.model_validate(_read("meeting.json"))
    events = TypeAdapter[list[Any]](list[ToPage]).validate_python(_read("events.json"))
    records = TypeAdapter(list[DecisionRecord]).validate_python(_read("decisions.json"))
    start, *_, end = TypeAdapter[list[Any]](list[FromPage]).validate_python(_read("requests.json"))

    earlier = [record for record in records if record.shared.decided_at < meeting.began_at]
    for record in earlier:
        yield 0, RecordWritten(record=_when_decided(record))
    yield 0, start.model_copy(update={"request": uuid.uuid4().hex})

    unwritten = {record.shared.id: record for record in records if record not in earlier}
    suggestion: Suggestion | None = None
    for _, group in groupby(events, _proposed_together):
        together = list(group)
        event = together[0]
        at = event.at or 0
        yield at, SoundReached(at=at)
        match event:
            case StepMade(step=step):
                actions = tuple(made.step.action for made in together)
                for action in actions:
                    if isinstance(action, ChangeCard) and action.changes.record in unwritten:
                        record = unwritten.pop(action.changes.record)
                        yield at, RecordWritten(record=record)
                        for old in records:
                            if old.shared.id in record.shared.replaces:
                                yield at, RecordWritten(record=old)
                if suggestion is not None and actions == (suggestion.action,):
                    name, by = suggestion.id, step.author.name
                    yield at, AnswerSuggestion(request=uuid.uuid4().hex, by=by, suggestion=name, take=True)
                else:
                    yield at, StepsProposed(author=step.author, lines=step.lines, actions=actions)
            case SuggestionMade(suggestion=made) if made.state == "open":
                suggestion = made
                yield at, StepsProposed(author=Author(kind="agent"), lines=made.lines, actions=(made.action,))
            case Health():
                yield from ((at, part) for part in (event.sound, *event.services, *event.money))
            case Heard() | Speakers() | AgentChanged() | AnswerGiven() | FinalQuestionAsked() | HandUp() | HandDown():
                yield at, event
    yield meeting.length or 0, end.model_copy(update={"request": uuid.uuid4().hex})


def _proposed_together(event: Any) -> Any:
    """Steps with the same time, author and lines are one batch. Everything else comes alone."""
    if isinstance(event, StepMade):
        return event.step.at, event.step.author, event.step.lines
    return id(event)


def _when_decided(record: DecisionRecord) -> DecisionRecord:
    """An earlier decision was final until this meeting replaced it."""
    if record.shared.replaced_by is None:
        return record
    shared = record.shared.model_copy(update={"status": "final", "replaced_by": None})
    return record.model_copy(update={"shared": shared})


async def play(bus: Bus, speed: float = 1) -> None:
    """Publish everything at the sample's own pace, or at so many times that."""
    now = 0
    for at, message in messages():
        await asyncio.sleep((at - now) / 1000 / speed)
        now = at
        bus.publish(message)
