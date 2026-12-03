"""What Claude is shown to understand a question or an order: the records, the board and the last lines of talk."""

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from ..brand import brand
from ..contracts.decision import DecisionRecord
from ..contracts.events import Line
from ..hub.state import State
from ..notes.words import line_for_claude, settled_lines

ANSWERS_BEFORE = 3
HAND_UP = "(They called on your raised hand.)"
"""Stands for the question when nobody asked one."""


def team(state: State, records: Mapping[str, DecisionRecord]) -> dict[str, Any]:
    """What stays the same for a while, so Claude can remember it."""
    meeting = state.meeting
    assert meeting is not None
    return {
        "agent": brand().agent.name,
        "meeting": meeting.title,
        "people": meeting.people,
        "today": f"{meeting.began_at:%A %Y-%m-%d}",
        "records": _by_day(records),
    }


def team_for_answers(
    state: State, records: Mapping[str, DecisionRecord], jobs_before: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    """The same with the jobs and records of earlier meetings. It's equal for every question of a meeting."""
    return {**team(state, _of_meeting(state, records, this=False)), "jobs_before": list(jobs_before)}


def records_today(state: State, records: Mapping[str, DecisionRecord]) -> list[dict[str, Any]]:
    return _by_day(_of_meeting(state, records, this=True))


def _by_day(records: Mapping[str, DecisionRecord]) -> list[dict[str, Any]]:
    """The oldest first, because several may have been decided on the same day."""
    return [_record(record) for record in sorted(records.values(), key=lambda record: record.shared.decided_at)]


def _of_meeting(state: State, records: Mapping[str, DecisionRecord], this: bool) -> dict[str, DecisionRecord]:
    now = state.meeting.id if state.meeting else None
    return {name: record for name, record in records.items() if (record.shared.meeting_id == now) is this}


def open_jobs(meetings: Iterable[State]) -> list[dict[str, Any]]:
    """The jobs that weren't finished in these meetings. One that comes in several is there once, as it was last."""
    found: dict[str, dict[str, Any]] = {}
    for state in meetings:
        assert state.meeting is not None
        for card in state.replay.board.cards:
            if card.kind != "job" or card.withdrawn is not None:
                continue
            same = card.text.casefold().strip()
            found.pop(same, None)
            if card.status == "open":
                due = card.due and card.due.isoformat()
                from_day = f"{state.meeting.began_at:%Y-%m-%d}"
                found[same] = _filled({"text": card.text, "owner": card.owner, "due": due, "from_meeting": from_day})
    return list(found.values())


def _record(record: DecisionRecord) -> dict[str, Any]:
    shared, private = record.shared, record.private
    return _filled(
        {
            "id": shared.id,
            "status": shared.status,
            "title": shared.title,
            "choice": shared.choice,
            "why": shared.why,
            "rejected": [_filled({"option": one.option, "why": one.why}) for one in shared.rejected],
            "only_while": [condition.text for condition in shared.conditions],
            "replaced_by": shared.replaced_by,
            "decided": f"{shared.decided_at:%Y-%m-%d}",
            "owner": private.owner,
            "said": private.moment and private.moment.words,
            "said_by": private.moment and private.moment.speaker,
        }
    )


def board(state: State) -> list[dict[str, Any]]:
    asked = {question.card for question in state.questions.values()}
    rejects: dict[str, str] = {}
    supports: dict[str, str] = {}
    for link in state.replay.board.links:
        if link.withdrawn is None and link.kind in ("rejects", "supports"):
            (rejects if link.kind == "rejects" else supports)[link.source] = link.target
    return [
        _filled(
            {
                "id": card.id,
                "kind": card.kind,
                "text": card.text,
                "status": card.status,
                "under": card.parent,
                "supports": supports.get(card.id),
                "rejects": rejects.get(card.id),
                "owner": card.owner,
                "due": card.due and card.due.isoformat(),
                "asked": card.id in asked,
            }
        )
        for card in state.replay.board.cards
        if card.withdrawn is None
    ]


def talk(state: State, most: int, but: Sequence[Line] = ()) -> list[dict[str, Any]]:
    """The last lines before these."""
    skip = {line.id for line in but}
    until = but[0].start if but else state.clock
    lines = [line for line in settled_lines(state) if line.id not in skip and line.start <= until]
    return [line_for_claude(line, state) for line in lines[max(len(lines) - most, 0) :]]


def answered(state: State) -> list[dict[str, str]]:
    """What it was asked before, and what people heard of its answers."""
    answers = list(state.answers.values())
    return [
        {"question": answer.question or HAND_UP, "answer": answer.text if answer.voice == "off" else answer.said}
        for answer in answers[-ANSWERS_BEFORE:]
    ]


def _filled(values: dict[str, Any]) -> dict[str, Any]:
    return {name: value for name, value in values.items() if value}
