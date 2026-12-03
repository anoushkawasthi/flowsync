"""From a decision that a person settled to its record, and what keeps the record true afterwards.

Claude writes the record from the talk around the decision. Each reason, rejected option and condition has to come with
words that were really said, or it's left out. When Claude can't be reached, the record is made from the board alone,
because a person's answer must not get lost.

The shared half goes into the project's repo, so people's names are taken out of it. An ID can't be changed later, so it
has none of the names that are known from any meeting.
"""

import logging
from collections.abc import Iterable, Mapping, Set
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

from ..claude import Checker, Claude, prompt
from ..contracts.decision import (
    Comparison,
    Condition,
    ConditionCheck,
    Covers,
    DateCheck,
    DecisionMoment,
    DecisionRecord,
    NumberCheck,
    PrivateDecision,
    RejectedOption,
    SharedDecision,
    VersionCheck,
)
from ..contracts.events import Line
from ..contracts.replay import UNDONE
from ..contracts.steps import Card, CardLink
from ..hub.state import State
from .names import People, tidy
from .words import as_json, line_for_claude, name_for, people_in, settled_lines, speaker_of

log = logging.getLogger(__name__)

JOB = "record"
VERSION = 1


# What Claude sends back


class _Why(BaseModel):
    text: str
    said: str


class _Rejected(BaseModel):
    option: str
    why: str
    said: str


class _Condition(BaseModel):
    text: str
    said: str
    kind: Literal["number", "date", "version", "only_a_person_can_tell"]
    what: str
    comparison: Literal["below", "at_most", "exactly", "at_least", "above"] | None
    value: str


class Reply(BaseModel):
    title: str
    choice: str
    why: list[_Why]
    rejected: list[_Rejected]
    conditions: list[_Condition]
    areas: list[str]
    deciding_line: str
    deciding_words: str


@dataclass(frozen=True)
class Settled:
    """Who made a card final, and when in the meeting."""

    by: str | None
    at: int
    lines: tuple[str, ...]
    """The lines that made it sound decided, the deciding one last. Empty if nobody said it aloud."""


@dataclass(frozen=True)
class Around:
    """What's on the board about a decision. When it changes, the record is written again."""

    card: str
    reasons: tuple[tuple[str, str, str], ...]
    """The reason, whether it supports or rejects, and which card."""
    others: tuple[str, ...]
    """The other options of the same question."""


def around(card: Card, state: State) -> tuple[Around, list[Card]]:
    """What's on the board about this decision, and the cards that say so."""
    board = state.replay.board
    live = {other.id: other for other in board.cards if other.withdrawn is None}
    others = [
        other
        for other in live.values()
        if card.parent is not None and other.parent == card.parent and other.kind == "option" and other.id != card.id
    ]
    about = {card.id, *(other.id for other in others)}
    reasons: list[tuple[Card, CardLink]] = [
        (live[link.source], link)
        for link in board.links
        if link.withdrawn is None
        and link.kind in ("supports", "rejects")
        and link.target in about
        and link.source in live
    ]
    seen = Around(
        card=card.text,
        reasons=tuple((reason.text, link.kind, live[link.target].text) for reason, link in reasons),
        others=tuple(other.text for other in others),
    )
    question = [live[card.parent]] if card.parent in live else []
    return seen, [*question, *others, *(reason for reason, _ in reasons)]


async def write_record(
    claude: Claude,
    state: State,
    card: Card,
    settled: Settled,
    records: Mapping[str, DecisionRecord],
    others: Set[str],
    lines_around: int,
) -> DecisionRecord:
    """Write the record of a final card. If it has one, only what was said about it changes.

    `others` are the names from other meetings.
    """
    seen, cards = around(card, state)
    talk = _talk_about([card, *cards], settled, state, lines_around)
    if not talk:
        return plain_record(state, card, settled, records, others)
    texts = [line.text for line in talk]

    def check(reply: Reply, checker: Checker) -> DecisionRecord:
        people = _people(state, settled, others)
        shared = {
            "title": _clean(reply.title.strip() or card.text, people, in_doubt=True),
            "choice": _clean(reply.choice.strip() or card.text, people),
            "why": " ".join(
                _clean(why.text.strip(), people)
                for why in reply.why
                if why.text.strip() and checker.quote(why.said, *texts)
            ),
            "rejected": _rejected(
                (_clean(one.option.strip(), people), _clean(one.why.strip(), people))
                for one in reply.rejected
                if one.option.strip() and checker.quote(one.said, *texts)
            ),
            "conditions": tuple(
                Condition(text=_clean(one.text.strip(), people), check=_check(one))
                for one in reply.conditions
                if one.text.strip() and checker.quote(one.said, *texts)
            ),
            "covers": Covers(areas=tuple(_clean(area.strip(), people) for area in reply.areas if area.strip())),
        }
        moment = None
        lines = {line.id: line for line in talk}
        if checker.known(reply.deciding_line, lines):
            line = lines[reply.deciding_line]
            moment = _moment(line, checker.quote(reply.deciding_words, line.text), state)
        return _record(state, card, settled, records, people, shared, moment)

    data = as_json(
        {
            "decision": card.text,
            "others": seen.others,
            "reasons": [{"text": text, stance: target} for text, stance, target in seen.reasons],
            "already_decided": [
                {"text": other.text, "turned_down": _turned_down(other, records)}
                for other in state.replay.board.cards
                if other.kind == "decision" and other.withdrawn is None and other.id != card.id
            ],
            "settled_by": settled.lines,
            "talk": [line_for_claude(line, state) for line in talk],
        }
    )
    return (await claude.ask(JOB, prompt("record", VERSION), data, reply=Reply, check=check)).value


def plain_record(
    state: State, card: Card, settled: Settled, records: Mapping[str, DecisionRecord], others: Set[str]
) -> DecisionRecord:
    """The record as far as the board alone can tell."""
    seen, _ = around(card, state)
    people = _people(state, settled, others)

    def reasons(stance: str, target: str) -> str:
        texts = [why for why, how, about in seen.reasons if how == stance and about == target]
        return ". ".join(_clean(why.rstrip("."), people) for why in texts) + ("." if texts else "")

    shared = {
        "title": _clean(card.text, people, in_doubt=True),
        "choice": _clean(card.text, people),
        "why": reasons("supports", card.text),
        "rejected": tuple(
            RejectedOption(option=_clean(other, people), why=reasons("rejects", other)) for other in seen.others
        ),
    }
    return _record(state, card, settled, records, people, shared, None)


def _people(state: State, settled: Settled, others: Set[str]) -> People:
    return People(people_in(state) | others | ({settled.by} if settled.by else set()))


def _clean(text: str, people: People, *, in_doubt: bool = False) -> str:
    """A text for the shared half."""
    text = people.out_of(tidy(text), in_doubt=in_doubt)
    return text[:1].upper() + text[1:]


def _record(
    state: State,
    card: Card,
    settled: Settled,
    records: Mapping[str, DecisionRecord],
    people: People,
    shared: dict[str, Any],
    moment: DecisionMoment | None,
) -> DecisionRecord:
    meeting = state.meeting
    assert meeting is not None
    before = records.get(card.record or "")
    if before is not None:
        # The moment stays, because its voice clip may have been cut already.
        private = before.private.model_copy(
            update={"moment": before.private.moment or moment, "confirmed_by": settled.by, "owner": card.owner}
        )
        return DecisionRecord(shared=before.shared.model_copy(update=shared), private=private)
    if moment is None and settled.lines and (line := state.lines.get(settled.lines[-1])):  # old talk is deleted
        moment = _moment(line, None, state)
    return DecisionRecord(
        shared=SharedDecision(
            id=name_for("decision", people.out_of_id(shared["title"]), records),
            status="final",
            decided_at=meeting.began_at + timedelta(milliseconds=settled.at),
            meeting_id=meeting.id,
            **shared,
        ),
        private=PrivateDecision(owner=card.owner, confirmed_by=settled.by, moment=moment),
    )


def _turned_down(card: Card, records: Mapping[str, DecisionRecord]) -> list[str]:
    record = records.get(card.record or "")
    return [one.option for one in record.shared.rejected] if record else []


def _rejected(options: Iterable[tuple[str, str]]) -> tuple[RejectedOption, ...]:
    """Each option once, with every reason that was given against it."""
    found: dict[str, RejectedOption] = {}
    for option, why in options:
        before = found.get(option.casefold(), RejectedOption(option=option, why=""))
        found[option.casefold()] = before.model_copy(update={"why": f"{before.why} {why}".strip()})
    return tuple(found.values())


def _moment(line: Line, words: str | None, state: State) -> DecisionMoment | None:
    """Where it was said. The times are the whole line's."""
    if line.end <= line.start:
        return None
    return DecisionMoment(
        words=words or line.text,
        speaker=speaker_of(line, state),
        start=line.start,
        end=line.end,
        clip=None,
        no_clip="being_cut",
    )


def _talk_about(cards: Iterable[Card], settled: Settled, state: State, around: int) -> list[Line]:
    """The lines these cards came from, with the ones just before and after each."""
    lines = settled_lines(state)
    named = {line for card in cards for line in card.lines} | set(settled.lines)
    wanted: set[int] = set()
    for place, line in enumerate(lines):
        if line.id in named:
            wanted.update(range(place - around, place + around + 1))
    return [line for place, line in enumerate(lines) if place in wanted]


def _check(one: _Condition) -> ConditionCheck | None:
    """The condition for a computer, if it can be one."""
    comparison: Comparison | None = one.comparison
    if one.kind == "only_a_person_can_tell" or comparison is None:
        return None
    try:
        match one.kind:
            case "number":
                number = float(one.value.replace(",", "").replace("_", ""))
                return NumberCheck(what=one.what, comparison=comparison, value=number)
            case "date":
                return DateCheck(comparison=comparison, value=date.fromisoformat(one.value))
            case "version":
                return VersionCheck(what=one.what, comparison=comparison, value=one.value)
    except (ValueError, ValidationError):
        log.info("a computer can't check %s", one.text)
        return None


def follow_board(card: Card, state: State, records: Mapping[str, DecisionRecord]) -> DecisionRecord | None:
    """The record of this card as the board has it now, or None if nothing is different.

    A person may undo a decision, withdraw it or replace it. The record then says so, and the pull request check no
    longer warns about it.
    """
    record = records.get(card.record or "")
    if record is None:
        return None
    shared, private = record.shared, record.private
    board = state.replay.board
    cards = {other.id: other for other in board.cards}
    replaces = [link for link in board.links if link.kind == "replaces"]
    # A person kept both. The agent's links only say what the talk was about.
    conflicts = [link for link in board.links if link.kind == "conflicts_with" and link.author.kind == "person"]

    def record_of(other: str) -> str | None:
        name = cards[other].record
        return name if name in records and name != shared.id else None

    def named(before: tuple[str, ...], links: list[tuple[CardLink, str]]) -> tuple[str, ...]:
        """The records it named before and those it's linked to now, without those whose link was withdrawn."""
        linked = [(link, name) for link, other in links if (name := record_of(other))]
        now = [name for link, name in linked if link.withdrawn is None]
        gone = {name for link, name in linked if link.withdrawn is not None} - {*now}
        return tuple(dict.fromkeys((*(name for name in before if name not in gone), *now)))

    newer = [
        name
        for link in replaces
        if link.target == card.id and link.withdrawn is None and (name := record_of(link.source))
    ]
    status, replaced_by = shared.status, shared.replaced_by
    if card.withdrawn is not None:
        only_taken_off = card.withdrawn == UNDONE and (state.meeting is None or shared.meeting_id != state.meeting.id)
        if card.locked and not only_taken_off:  # a person did it, and not the agent tidying up
            status, replaced_by = "withdrawn", None
    elif card.kind != "decision":
        status, replaced_by = "idea", None
    elif card.status == "replaced":
        if newer:
            status, replaced_by = "replaced", newer[-1]
    elif card.status in ("final", "needs_another_look"):
        status, replaced_by = card.status, None

    changes: dict[str, Any] = {"status": status, "replaced_by": replaced_by}
    changes["replaces"] = named(shared.replaces, [(link, link.target) for link in replaces if link.source == card.id])
    changes["conflicts_with"] = named(
        shared.conflicts_with,
        [(link, link.target) for link in conflicts if link.source == card.id]
        + [(link, link.source) for link in conflicts if link.target == card.id],
    )
    meeting = state.meeting
    if meeting is not None and shared.meeting_id == meeting.id:
        private = private.model_copy(update={"owner": card.owner, "moment": _with_speaker(private.moment, state)})
    new = DecisionRecord(shared=shared.model_copy(update=changes), private=private)
    return None if new == record else new


def _with_speaker(moment: DecisionMoment | None, state: State) -> DecisionMoment | None:
    """The moment with the name of the voice, which people often give later."""
    if moment is None:
        return None
    for line in state.lines.values():
        if line.start == moment.start and line.end == moment.end and (name := speaker_of(line, state)):
            return moment.model_copy(update={"speaker": name})
    return moment
