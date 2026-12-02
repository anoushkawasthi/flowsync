"""Plays made-up meetings through the raised hand, with the hub's real board, to see when it goes up.

The records are the right ones, as if the notes had written them and a person had settled them. Those of earlier
meetings are there from the start, and the others from the line that settled them. Nobody reacts to a hand.

The meeting waits while Claude thinks, so the same replies always give the same hands. `in_time` plays it at real speed
in place of that, and then the times are what people would see.
"""

import asyncio
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from pydantic import BaseModel, ConfigDict

from ..brand import brand
from ..bus import Bus
from ..called.dialogue import decisions, record_of, rest
from ..claude import Claude
from ..claude.offline import Replies
from ..contracts.base import Pattern
from ..contracts.decision import DecisionMoment, DecisionRecord, PrivateDecision, SharedDecision
from ..contracts.events import AgentChanged, Hand, HandDown, HandUp, Heard, Line, Meeting
from ..contracts.inside import RecordWritten, SoundReached
from ..hearing.dialogue import Version, dialogue, lines_of
from ..hearing.script import SETTLES_AFTER
from ..hub.engine import Engine, HubSettings
from ..hub.state import State
from ..hub.store import Store
from ..notes.dialogue import BEGAN_AT, replies_to
from ..settings import load
from .watch import TAKEN, HandSettings, Watch

SILENCE = 30_000
"""Milliseconds after the last line."""
BETWEEN = 700
WORD = 360
"""Milliseconds between two lines, and for a word, when there's no sound that says it."""


@dataclass(frozen=True)
class Talk:
    """A made-up meeting."""

    meeting: Meeting
    lines: list[Line]
    records: list[tuple[str | None, DecisionRecord]]
    """Each record, and the line that settles it. None if it's from an earlier meeting."""
    hand: tuple[str, frozenset[str]] | None
    """The decision that the hand should go up for, and the lines that go against it."""
    replies: Replies


@dataclass(frozen=True)
class Raised:
    hand: Hand
    at: int
    """When it went up, in the meeting."""
    after: int
    """How long after the last word of what it's about, in milliseconds."""
    down: str | None


@dataclass
class Played:
    talk: Talk
    raised: list[Raised] = field(default_factory=list)

    @property
    def wrong(self) -> list[Raised]:
        """Every hand but the first one that should go up."""
        return [one for one in self.raised if one is not self.right]

    @property
    def right(self) -> Raised | None:
        if self.talk.hand is None:
            return None
        decision, lines = self.talk.hand
        return next((one for one in self.raised if one.hand.record == decision and lines & {*one.hand.lines}), None)

    @property
    def missed(self) -> bool:
        return self.talk.hand is not None and self.right is None


def test_dialogue(version: Version) -> Talk:
    known = dialogue(version)
    records: list[tuple[str | None, DecisionRecord]] = []
    for card in decisions(version):
        last = max(card.lines, key=lambda name: int(name.removeprefix("line-")))
        records.append((last, record_of(card, version)))
    up = [one for one in known.answers.against_a_decision if one.hand == "up"]
    return Talk(
        meeting=_meeting("login-and-database", known.title, known.people, known.words, BEGAN_AT),
        lines=lines_of(version),
        records=records,
        hand=(f"decision-{up[0].card}", frozenset(up[0].lines)) if up else None,
        replies=replies_to(version),
    )


class _File(BaseModel):
    """A made-up meeting as a file. The README of such a file is this pattern."""

    model_config = ConfigDict(extra="forbid")

    title: str
    people: tuple[str, ...]
    words: tuple[str, ...]
    began_at: datetime
    records: list[dict[str, Any]]
    """Each as in a `SharedDecision`, with the line `after` which it's final. Null stands for an earlier meeting."""
    lines: list[tuple[str, str, str]]
    """ID, voice and words. `{agent}` stands for the agent's name."""
    hand: dict[str, Any] | None
    only_sounds_like_it: list[dict[str, Any]] = []
    """For people to read: talk that a hand shouldn't go up for, and why."""


def talk_in(path: Path) -> Talk:
    """The made-up meeting in this file. Its saved replies are in the folder of the same name."""
    file = _File.model_validate_json(path.read_text(encoding="utf-8").replace("{agent}", brand().agent.name))
    meeting = _meeting(path.stem.replace("_", "-"), file.title, file.people, file.words, file.began_at)
    lines, at = [], 1000
    for name, speaker, text in file.lines:
        end = at + WORD * len(text.split())
        lines.append(Line(id=name, speaker=speaker, text=text, start=at, end=end, settled=True))
        at = end + BETWEEN
    by_name = {line.id: line for line in lines}
    records: list[tuple[str | None, DecisionRecord]] = []
    for values in file.records:
        after = values.pop("after")
        line = by_name.get(after)
        decided = file.began_at + timedelta(milliseconds=line.end) if line else file.began_at - timedelta(days=21)
        shared = SharedDecision(
            status="final", decided_at=decided, meeting_id=meeting.id if line else "meeting-earlier", **values
        )
        moment = line and DecisionMoment(
            words=line.text, speaker=None, start=line.start, end=line.end, clip=None, no_clip="no_sound"
        )
        records.append((after, DecisionRecord(shared=shared, private=PrivateDecision(moment=moment))))
    hand = (file.hand["record"], frozenset(file.hand["lines"])) if file.hand else None
    return Talk(meeting, lines, records, hand, Replies(path.with_suffix("")))


def _meeting(name: str, title: str, people: tuple[str, ...], words: tuple[str, ...], began_at: datetime) -> Meeting:
    return Meeting(
        id=f"meeting-{name}",
        title=title,
        mode="recording",
        people=people,
        words=words,
        began_at=began_at,
        length=None,
    )


async def play(claude: Claude, talk: Talk, in_time: bool = False) -> Played:
    with TemporaryDirectory(prefix="buildberry-hand-") as folder:
        store = Store(Path(folder))
        with store.in_one_piece():
            store.save(State(), State(meeting=talk.meeting))
            for after, record in talk.records:
                if after is None:
                    store.save_record(record)
        try:
            return await _play(claude, talk, store, Path(folder), in_time)
        finally:
            store.close()


async def _play(claude: Claude, talk: Talk, store: Store, folder: Path, in_time: bool) -> Played:
    bus = Bus()
    engine = Engine(bus, store, load("hub", HubSettings))
    watch = Watch(bus, claude, store, load("hand", HandSettings), folder)
    began = time.monotonic()

    async def listen() -> None:
        async for message in to_watch:
            watch.take(message)

    ups: list[tuple[Hand, int]] = []
    downs: dict[str, str] = {}
    ends = {line.id: line.end for line in talk.lines}
    now = 0

    async def note() -> None:
        async for message in hands:
            if isinstance(message, HandUp):
                ups.append((message.hand, round((time.monotonic() - began) * 1000) if in_time else now))
            elif isinstance(message, HandDown):
                downs[message.hand] = message.because

    hands, to_watch = bus.subscribe(HandUp, HandDown), bus.subscribe(*TAKEN)
    running = [asyncio.create_task(one) for one in (engine.run(), listen(), note())]
    try:
        bus.publish(AgentChanged(at=0, state="listening"))
        for now, message in _arrives(talk):
            if in_time:
                await asyncio.sleep(now / 1000 - (time.monotonic() - began))
            bus.publish(message)
            if not in_time:
                await rest(lambda: watch.busy, watch.settle)
    finally:
        watch.close()
        for task in running:
            task.cancel()
        await asyncio.gather(*running, return_exceptions=True)
    raised = [Raised(hand, at, at - max(ends[line] for line in hand.lines), downs.get(hand.id)) for hand, at in ups]
    return Played(talk, raised)


def _arrives(talk: Talk) -> Iterator[tuple[int, Pattern]]:
    """What's published, and when. Each line is heard once while it's being said, and again when it's settled."""
    arrives: list[tuple[int, Pattern]] = []
    for line in talk.lines:
        middle = (line.start + line.end) // 2
        begun = line.model_copy(update={"text": line.text.split()[0], "end": middle, "settled": False})
        arrives.append((min(line.start + 400, middle), Heard(at=middle, line=begun)))
        settled = line.end + SETTLES_AFTER
        arrives.append((settled, Heard(at=settled, line=line)))
        arrives += [(settled, RecordWritten(record=record)) for after, record in talk.records if after == line.id]
    arrives += [(at, SoundReached(at=at)) for at in range(1000, talk.lines[-1].end + SILENCE, 1000)]
    yield from sorted(arrives, key=lambda one: one[0])


def report(played: Played) -> str:
    """Every hand, and whether it should have gone up."""
    lines = [f"{played.talk.meeting.title}: {len(played.talk.lines)} lines, {played.talk.lines[-1].end / 1000:.0f} s"]
    for one in played.raised:
        mark = "right" if one is played.right else "WRONG"
        hand = one.hand
        lines.append(
            f"  {mark}: up at {one.at / 1000:.1f} s, {one.after / 1000:.1f} s after {', '.join(hand.lines)}, "
            f"about {hand.record or hand.card}, then {one.down or 'still up'}\n    {hand.sentence}"
        )
    if played.missed:
        lines.append("  MISSED: no hand for what goes against a decision")
    if not played.raised and not played.missed:
        lines.append("  no hand, and that's right")
    return "\n".join(lines)
