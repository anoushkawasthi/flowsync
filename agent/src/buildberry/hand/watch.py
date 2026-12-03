"""Follows a meeting, and decides when the agent's hand goes up and down.

1. Every few seconds the new talk goes to the judge, together with every final decision. What may go against one is a
   reason to look closer. So is a final decision without an owner, or an open question, that nobody has mentioned for
   minutes.
2. After a conflict the team gets some seconds to notice by itself.
3. Meanwhile, after two turns or a little time, Claude looks again, with what was said since. If that isn't clear, the
   hand stays down.
4. When the seconds are over, it goes up in the next pause between two lines. If somebody said something since the last
   look that may be about it, Claude looks once more first.

An answer that names the decision keeps the hand down, or lowers it, if it was asked for after the proposal. One that
was asked for before, such as a summary, says nothing about the proposal. While the agent answers, a conflict doesn't
get too old.

One sentence raises one hand, however many decisions it goes against.

When a person makes a decision final that goes against an older one, the board asks about it. Then the hand goes down,
and it isn't raised for that older decision any more in this meeting.

All times are the meeting's own, so kept sound that arrives late raises no hand about something long past.
"""

import asyncio
import logging
import re
from collections.abc import Coroutine, Iterable, Sequence
from dataclasses import dataclass, field
from itertools import batched, pairwise
from pathlib import Path
from typing import Any
from uuid import uuid4

from pydantic import Field

from ..bus import Bus
from ..called.name import in_sentences
from ..called.rest import Rest
from ..claude import Claude, ClaudeError, find_quote
from ..contracts.base import Ms, Pattern
from ..contracts.events import (
    AgentChanged,
    Answer,
    AnswerGiven,
    Ask,
    ConflictQuestionAsked,
    Hand,
    HandDown,
    HandUp,
    Heard,
    Line,
    SoundHealth,
    Speakers,
    StepMade,
)
from ..contracts.inside import (
    AnswerPiece,
    ComparingDecisions,
    ForgetTalk,
    MeetingEnded,
    MeetingStarted,
    RecordSaved,
    SoundReached,
)
from ..contracts.steps import Card
from ..hub.state import State
from ..hub.store import Store
from ..judge import judge_statement
from ..notes.words import settled_lines
from ..settings import Settings, SettingsError
from .look import About, Looked, look
from .saved import Outcome, SavedHand, forget_hands, save, saved_hands

log = logging.getLogger(__name__)

TAKEN: tuple[type[Pattern], ...] = (
    MeetingStarted,
    MeetingEnded,
    SoundReached,
    SoundHealth,
    Heard,
    Ask,
    Speakers,
    StepMade,
    RecordSaved,
    AgentChanged,
    AnswerGiven,
    ComparingDecisions,
    ConflictQuestionAsked,
    HandDown,
    ForgetTalk,
)
"""What it has to be handed, in the order it was published."""

type Place = tuple[Ms, int]
"""Where in the talk something was said: the start of its line, and how many letters of the line come before it."""

HOUR: Ms = 3_600_000
BUSY = ("thinking", "speaking")
"""What the agent does when it answers."""
STILL_SPEAKING: Ms = 5000
"""A line that hasn't settled and hasn't grown for this long doesn't stand for somebody who speaks."""
MOST_LINES = 12
"""The most lines in one batch, and around a question that was forgotten."""

_SECOND_THOUGHTS = re.compile(
    r"\b(?:ruko|ruk|wait|hold on|mana|yaad|remember|forgot|bhool\w*|decide\w*|decision|earlier|against|actually|cancel|"
    r"galat|wrong|nahi karna|nahi karte|mat kar\w*|rehne do|chhodo|chodo|instead|badal\w*)\b",
    re.I,
)
_COMMON = re.compile(
    r"about|after|alone|also|anybody|every|everybody|from|have|into|keep|kept|made|make|more|most|needs|nobody|once|only|"
    r"other|over|same|that|their|them|there|they|this|time|until|used|uses|when|where|which|while|will|with|without|work"
)
"""Words of a record that say nothing about what it's about."""


class HandSettings(Settings):
    batch_seconds: float = Field(ge=0)
    lines_before: int = Field(ge=0)
    turns: int = Field(ge=1)
    wait_seconds: float = Field(ge=0)
    notice_seconds: float = Field(ge=0)
    looks: int = Field(ge=1)
    late_seconds: float = Field(ge=0)
    down_seconds: float = Field(gt=0)
    hands_an_hour: int = Field(ge=0)
    reminders_an_hour: int = Field(ge=0)
    forgotten_minutes: float = Field(ge=0)


@dataclass
class _Reason:
    """Something the hand may go up for."""

    about: About
    since: Ms
    """The time until the second look counts from here."""
    end: Ms
    """When it was said. For a reminder, when it was first looked at."""
    place: Place
    """Where it was first said."""
    looks: int = 0
    looking: bool = False
    read: set[str] = field(default_factory=set)
    """The lines that its last look knew."""
    stands: Looked | None = None
    said_again: Ms = 0
    """When somebody last said the same. The team's time to notice counts from here."""
    more: "_Reason | None" = None
    """The same with what was said during a look. It takes over if that look doesn't find that it stands."""
    words: re.Pattern[str] = field(init=False)

    def __post_init__(self) -> None:
        self.said_again = self.end
        found = {word.lower() for text in self.about.texts for word in re.findall(r"\w{4,}", text)}
        names = sorted(word for word in found if not _COMMON.fullmatch(word))
        self.words = re.compile(rf"\b(?:{'|'.join(names) or '(?!)'})\b", re.I)

    def may_be_about_it(self, line: Line) -> bool:
        return bool(self.words.search(line.text) or _SECOND_THOUGHTS.search(line.text))


class Watch:
    def __init__(self, bus: Bus, claude: Claude, store: Store, settings: HandSettings, folder: Path) -> None:
        self._bus = bus
        self._claude = claude
        self._store = store
        self._settings = settings
        self._folder = folder
        self._records = store.records()
        self._tasks: set[asyncio.Task[None]] = set()
        self._all_heard = True
        self._comparing = False
        """Whether the board may be about to ask about a new decision."""
        self._open(store.latest())

    def take(self, message: Pattern) -> None:
        state = self._state
        match message:
            case MeetingStarted():
                if state.meeting is None or state.meeting.id != message.meeting.id:
                    self.close()
                    self._open(self._store.load(message.meeting.id) or State(meeting=message.meeting))
            case MeetingEnded():
                if state.meeting and state.meeting.id == message.meeting.id:
                    state.meeting = message.meeting
            case SoundReached():
                state.reach(message.at)
                self._rest.reach(message.at)
            case SoundHealth():
                self._all_heard = message.state not in ("reconnecting", "catching_up")
            case Heard():
                if self._rest.hear(message.line):
                    self._read.add(message.line.id)  # it's said to the agent
                state.lines[message.line.id] = message.line
                state.reach(max(message.at or 0, message.line.end))
            case Ask():
                if message.text is None:
                    self._rest.press(state.clock)
                else:
                    self._typed[message.text] = (state.clock, 0)
            case Speakers():
                state.speakers = {speaker.id: speaker for speaker in message.speakers}
            case StepMade():
                if message.step.number == state.replay.next_number:  # an earlier one came with what was saved
                    state.replay.apply(message.step)
                    state.steps.append(message.step)
            case RecordSaved():
                self._records[message.record.shared.id] = message.record
            case AgentChanged():
                if (message.state in BUSY) != (state.agent in BUSY):
                    self._busy_times.append(state.clock)
                state.agent = message.state
            case AnswerGiven():
                self._answered(message.answer)
            case ComparingDecisions():
                self._comparing = message.on
            case ConflictQuestionAsked():
                self._board_asks({older.record for older in message.question.against})
            case HandDown():
                self._down(message)
            case ForgetTalk():
                forget_hands(self._folder, message.before)
        self._go_on()

    @property
    def busy(self) -> bool:
        """Whether something is on its way."""
        return bool(self._tasks)

    @property
    def judging(self) -> bool:
        """Whether new talk is being compared with the decisions."""
        return self._judging

    async def settle(self) -> None:
        """Wait until nothing is on its way."""
        while self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)

    def close(self) -> None:
        """Drop what's on its way."""
        for task in self._tasks:
            task.cancel()

    def _open(self, saved: State) -> None:
        self._state = saved.copy()
        self._rest = Rest()
        for line in settled_lines(saved):
            self._rest.hear(line)
        self._read = {line.id for line in settled_lines(saved)}
        """The lines that were compared with the decisions, or don't have to be."""
        self._asked = -HOUR
        """When the last batch was sent to the judge."""
        self._judging = False
        self._conflicts: dict[str, _Reason] = {}
        """By the decision's ID."""
        self._raised_for: list[Place] = []
        """Where it was said what its hand went up for, for a conflict."""
        self._typed: dict[str, Place] = {}
        """When each typed question was asked."""
        self._answers: set[str] = set()
        """The answers it knows. The voice publishes them again as it speaks."""
        self._asked_about: dict[str, Place] = {}
        """Where the last question was asked whose answer names this decision."""
        self._busy_times: list[Ms] = [saved.clock] if saved.agent in BUSY else []
        """When the agent began to answer and when it was done, in turn."""
        questions = [*saved.conflict_questions.values(), *(one.question for one in saved.answered_conflicts.values())]
        self._board_asked = {older.record for question in questions for older in question.against}
        """The decisions that the board has asked about, because a new one goes against them."""
        self._reminder: _Reason | None = None
        self._looked_at: set[str] = set()
        """The cards that aren't looked at again as forgotten."""
        meeting = saved.meeting.id if saved.meeting else None
        self._hands = saved_hands(self._folder, meeting) if meeting else {}
        self._up: _Reason | None = None
        """What the raised hand is about."""
        self._hand: SavedHand | None = None
        if hand := next(iter(saved.hands.values()), None):
            self._hand = self._hands.get(hand.id) or SavedHand(hand=hand, up=saved.clock)
            said = tuple(saved.lines[line] for line in hand.lines if line in saved.lines)
            card = next((card for card in saved.replay.board.cards if card.id == hand.card), None)
            about = About(hand.reason, said, self._records.get(hand.record or ""), card)
            place = (said[0].start if said else saved.clock, 0)
            self._up = _Reason(about, saved.clock, saved.clock, place, read=set(self._read))

    # What's due

    def _go_on(self) -> None:
        state = self._state
        if not state.on:
            return
        self._judge_new_talk()
        for reason in [*self._conflicts.values()]:
            too_old = self._age(reason) > self._settings.late_seconds * 1000
            if too_old or not self._final(reason) or self._had_its_hand(reason):
                del self._conflicts[self._name(reason)]
            elif self._is_due(reason):
                self._look(reason)
        self._lower_if_over()
        if self._hand is None and self._may_raise():
            for reason in [*self._conflicts.values()] if not self._comparing else []:
                noticing = state.clock - reason.said_again < self._settings.notice_seconds * 1000
                if reason.stands and not reason.looking and not noticing:
                    self._raised_for.append(reason.place)
                    self._raise(reason, reason.stands)
                    return
            if not self._conflicts:
                self._remind()

    def _had_its_hand(self, reason: _Reason) -> bool:
        """Whether the hand went up for the same sentence already, because of another decision."""
        start, at = reason.place
        text = next((line.text for line in self._state.lines.values() if line.start == start), "")
        raised = [letters for line, letters in self._raised_for if line == start]
        return any(len(in_sentences(text[min(at, one) : max(at, one) + 1])) == 1 for one in raised)

    def _age(self, reason: _Reason) -> Ms:
        """How long ago somebody last said it, without the time the agent was answering."""
        now, said = self._state.clock, reason.said_again
        busy = sum(
            max((until[0] if until else now) - max(began, said), 0) for began, *until in batched(self._busy_times, 2)
        )
        return now - said - busy

    def _start(self, work: Coroutine[Any, Any, None]) -> None:
        task = asyncio.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._finished)

    def _finished(self, task: asyncio.Task[None]) -> None:
        self._tasks.discard(task)
        if task.cancelled():
            return
        if error := task.exception():
            log.error("the hand went wrong", exc_info=error)
        self._go_on()

    # The first look

    def _judge_new_talk(self) -> None:
        state, settings = self._state, self._settings
        if self._judging or state.clock - self._asked < settings.batch_seconds * 1000:
            return
        lines = settled_lines(state)
        late = state.clock - settings.late_seconds * 1000
        new = [line for line in lines if line.id not in self._read and line.end >= late][-MOST_LINES:]
        if not new:
            return
        before = _last(settings.lines_before, [line for line in lines if line.start < new[0].start])
        self._read.update(line.id for line in lines)
        decisions = [record.shared for record in self._records.values() if self._counts(record.shared.id)]
        if decisions:
            self._judging, self._asked = True, state.clock
            self._start(self._judge(state, before, [self._rest.of(line) for line in new]))

    def _counts(self, decision: str) -> bool:
        """Whether a conflict with this decision could still raise a hand. It does so once in a meeting at most."""
        raised = any(saved.hand.record == decision for saved in self._hands.values())
        asked = decision in self._board_asked
        return self._records[decision].shared.status == "final" and not raised and not asked

    async def _judge(self, state: State, before: list[Line], new: list[Line]) -> None:
        said = " ".join(line.text for line in new)
        decisions = [record.shared for record in self._records.values()]
        try:
            result = await judge_statement(self._claude, said, decisions, [line.text for line in before])
        except (ClaudeError, SettingsError) as error:
            log.warning("the talk wasn't compared with the decisions: %s", error)
            return
        finally:
            if state is self._state:
                self._judging = False
        if state is not self._state:
            return
        for conflict in (*result.conflicts, *result.unsure):
            lines = [line for line in new if find_quote(conflict.said_words, line.text)] or new
            record = self._records[conflict.decision]
            if not self._counts(conflict.decision) or self._was_decided_later(conflict.decision, lines[-1]):
                continue
            exchange = tuple(state.lines[line.id] for line in lines)
            place = _place(conflict.said_words, exchange) or (exchange[0].start, 0)
            if (asked := self._asked_about.get(conflict.decision)) and asked >= place:
                continue
            known = self._conflicts.get(conflict.decision)
            if known:
                if known.stands or (known.looks and known.read.issuperset(line.id for line in lines)):
                    known.said_again = max(known.said_again, lines[-1].end)
                    continue
                # First somebody proposes it, and then somebody agrees.
                earlier = (known.more or known).about.said
                exchange = (*earlier, *(line for line in exchange if line not in earlier))
                place = min(known.place, place)
            log.info("%s may go against %s", [line.id for line in exchange], conflict.decision)
            about = About("against_a_decision", exchange, record)
            reason = _Reason(about, exchange[-1].end, exchange[-1].end, place)
            if known and known.looking:
                known.more = reason
            else:
                self._conflicts[conflict.decision] = reason

    def _was_decided_later(self, decision: str, line: Line) -> bool:
        """Talk that led to a decision can't go against it."""
        record, meeting = self._records[decision], self._state.meeting
        moment = record.private.moment
        if meeting is None or record.shared.meeting_id != meeting.id or moment is None:
            return False
        return line.start < moment.end

    # The second look

    def _is_due(self, reason: _Reason) -> bool:
        if reason.looking:
            return False
        new = [line for line in self._after(reason) if line.id not in reason.read]
        if reason.looks and any(map(reason.may_be_about_it, new)):
            return True
        if reason.stands:
            return False
        return (
            _turns(self._after(reason, reason.since)) >= self._settings.turns
            or self._state.clock - reason.since >= self._settings.wait_seconds * 1000
        )

    def _after(self, reason: _Reason, at: Ms | None = None) -> list[Line]:
        """The lines that were said after it, or after this moment."""
        at = reason.end if at is None else at
        said = {line.id for line in reason.about.said}
        return [line for line in settled_lines(self._state) if line.start >= at and line.id not in said]

    def _look(self, reason: _Reason) -> None:
        if reason.looks >= self._settings.looks:
            self._forget(reason)
            return
        reason.looks += 1
        reason.looking, reason.stands = True, None
        self._start(self._look_again(self._state, reason))

    async def _look_again(self, state: State, reason: _Reason) -> None:
        lines = settled_lines(state)
        start = reason.about.said[0].start
        before = _last(self._settings.lines_before, [line for line in lines if line.start < start])
        since = self._after(reason)
        if reason is self._reminder:
            about_it = [line for line in since[:-MOST_LINES] if reason.words.search(line.text)]
            since = _last(MOST_LINES, about_it) + _last(MOST_LINES, since)
        reason.read = {line.id for line in lines}
        reason.since = state.clock
        try:
            looked = await look(self._claude, state, reason.about, before, since)
        except (ClaudeError, SettingsError) as error:
            log.warning("the hand stays down, because there was no second look: %s", error)
            looked = Looked("talking")  # it may go better once more
        finally:
            reason.looking = False
        if state is not self._state:
            return
        log.info("%s about %s: %s", reason.about.reason, self._name(reason), looked.now)
        if reason is self._up:
            if looked.now == "noticed":
                self._lower("settled")
        elif looked.now == "stands":
            reason.stands = looked
            if reason.more:
                reason.said_again = reason.more.said_again
        elif reason.more and self._conflicts.get(self._name(reason)) is reason:
            self._conflicts[self._name(reason)] = reason.more
        elif looked.now != "talking" or reason is self._reminder:
            self._forget(reason)

    def _forget(self, reason: _Reason) -> None:
        if reason is self._reminder:
            self._reminder = None
        elif self._conflicts.get(self._name(reason)) is reason:
            del self._conflicts[self._name(reason)]

    def _name(self, reason: _Reason) -> str:
        about = reason.about
        return about.record.shared.id if about.record else about.card.id if about.card else ""

    def _final(self, reason: _Reason) -> bool:
        """Whether its decision still counts. Somebody may have replaced it on the board."""
        record = self._records.get(reason.about.record.shared.id) if reason.about.record else None
        return record is not None and record.shared.status == "final"

    # What was forgotten

    def _remind(self) -> None:
        """Look for a decision without an owner, or an open question, that nobody has mentioned for minutes."""
        if reason := self._reminder:
            if self._is_due(reason):
                self._look(reason)
            elif reason.stands and not reason.looking:
                self._reminder = None
                self._raise(reason, reason.stands)
            return
        reminders = [one for one in self._last_hour() if one.hand.reason != "against_a_decision"]
        if len(reminders) >= self._settings.reminders_an_hour:
            return
        for card in self._state.replay.board.cards:
            if card.id in self._looked_at or not (about := self._forgotten(card)):
                continue
            self._looked_at.add(card.id)
            self._reminder = _Reason(about, self._state.clock, about.said[-1].end, (about.said[0].start, 0))
            self._look(self._reminder)
            return

    def _forgotten(self, card: Card) -> About | None:
        state = self._state
        if card.withdrawn is not None or any(saved.hand.card == card.id for saved in self._hands.values()):
            return None
        under = [one for one in state.replay.board.cards if one.parent == card.id and one.withdrawn is None]
        record = self._records.get(card.record or "")
        if card.kind == "question" and card.status == "open":
            if any(one.kind == "decision" for one in under):
                return None
            about = About("left_open", self._lines_of([card]), None, card)
        elif card.kind == "decision" and card.status == "final" and record is not None:
            if card.owner or record.private.owner or record.shared.status != "final" or any(one.owner for one in under):
                return None
            about = About("no_owner", self._lines_of([card]), record, card)
        else:
            return None
        touched = [line.end for line in self._lines_of([card, *under])]
        touched += [step.at for step in state.steps if getattr(step.action, "card", None) == card.id]
        if not about.said or state.clock - max(touched) < self._settings.forgotten_minutes * 60_000:
            return None
        return about

    def _lines_of(self, cards: Iterable[Card]) -> tuple[Line, ...]:
        names = {line for card in cards for line in card.lines}
        return tuple(line for line in settled_lines(self._state) if line.id in names)

    # Up and down

    def _last_hour(self) -> list[SavedHand]:
        return [saved for saved in self._hands.values() if saved.up > self._state.clock - HOUR]

    def _may_raise(self) -> bool:
        """Only in a pause, and not too often."""
        state = self._state
        speaking = any(
            not line.settled and line.text.strip() and line.end > state.clock - STILL_SPEAKING
            for line in state.lines.values()
        )
        return (
            not speaking
            and self._all_heard
            and state.agent in ("listening", "muted")
            and len(self._last_hour()) < self._settings.hands_an_hour
        )

    def _raise(self, reason: _Reason, looked: Looked) -> None:
        state, about = self._state, reason.about
        assert state.meeting is not None
        record = about.record.shared.id if about.record else None
        card = about.card or next((card for card in state.replay.board.cards if record and card.record == record), None)
        hand = Hand(
            id=f"hand-{uuid4().hex[:12]}",
            reason=about.reason,
            record=record,
            card=card.id if card else None,
            sentence=looked.sentence,
            lines=tuple(line.id for line in about.said),
        )
        self._forget(reason)
        self._up, self._hand = reason, SavedHand(hand=hand, up=state.clock)
        reason.looks = 0
        self._keep(self._hand)
        self._bus.publish(HandUp(at=state.now, hand=hand))
        log.info("the hand is up %.1f s after it was said: %s", (state.clock - reason.said_again) / 1000, hand.sentence)

    def _lower_if_over(self) -> None:
        if self._hand is None or self._up is None:
            return
        if self._state.clock - self._hand.up >= self._settings.down_seconds * 1000:
            self._lower("ignored")
        elif self._hand.hand.reason != "left_open" and not self._final(self._up):
            self._lower("settled")
        elif self._up.looks < self._settings.looks and not self._up.looking:
            new = [line for line in self._after(self._up) if line.id not in self._up.read]
            if any(map(self._up.may_be_about_it, new)):
                self._look(self._up)

    def _lower(self, because: Outcome) -> None:
        assert self._hand is not None
        self._bus.publish(HandDown(at=self._state.now, hand=self._hand.hand.id, because=because))

    def _down(self, message: HandDown) -> None:
        if self._hand is None or self._hand.hand.id != message.hand:
            return
        hand = self._hand
        self._hand = self._up = None
        self._keep(hand.model_copy(update={"down": self._state.clock, "outcome": message.because}))
        if message.because == "called_on":
            self._say(hand.hand)

    def _keep(self, hand: SavedHand) -> None:
        assert self._state.meeting is not None
        self._hands[hand.hand.id] = hand
        try:
            save(self._folder, self._state.meeting.id, hand)
        except OSError as error:
            log.error("what became of a hand couldn't be saved: %s", error)

    def _say(self, hand: Hand) -> None:
        """The one sentence, with the voice clip of the decision to play after it."""
        record = self._records.get(hand.record or "")
        moment = record.private.moment if record else None
        answer = Answer(
            id=f"answer-{uuid4().hex[:12]}",
            question=None,
            hand=hand.id,
            text=hand.sentence,
            records=(hand.record,) if record and hand.record else (),
            clip=moment.clip if moment else None,
            voice="off",
            said="",
        )
        self._bus.publish(AnswerPiece(answer=answer.id, text=answer.text))
        self._bus.publish(AnswerGiven(at=self._state.now, answer=answer))

    def _board_asks(self, decisions: set[str]) -> None:
        """The same conflict isn't raised twice. What the board asks is about what was decided, so that one stays."""
        self._board_asked |= decisions
        for decision in decisions:
            self._conflicts.pop(decision, None)
        if self._hand and self._hand.hand.record in decisions:
            self._lower("settled")

    def _answered(self, answer: Answer) -> None:
        """Who asked about the decision after the proposal has heard of it."""
        if answer.hand is not None or answer.id in self._answers:
            return
        self._answers.add(answer.id)
        asked = self._asked_at(answer.question or "")
        for decision in answer.records:
            self._asked_about[decision] = max(asked, self._asked_about.get(decision, asked))
            if (reason := self._conflicts.get(decision)) and asked >= reason.place:
                del self._conflicts[decision]
        if self._hand and self._up and self._hand.hand.record in answer.records and asked >= self._up.place:
            self._lower("settled")

    def _asked_at(self, question: str) -> Place:
        """Where this was last asked. If that can't be found, it was just now."""
        *_, words = in_sentences(question)
        said = _place(words.rstrip(" ,?.!…"), settled_lines(self._state), last=True)
        places = [place for place in (said, self._typed.get(question)) if place]
        return max(places, default=(self._state.clock, 0))


def _place(words: str, lines: Sequence[Line], last: bool = False) -> Place | None:
    """Where these words were said first, or last. They may go on from one line to the next."""
    for at in reversed(range(len(lines))) if last else range(len(lines)):
        line = lines[at]
        text = " ".join(one.text for one in lines[at : at + MOST_LINES])
        if quote := find_quote(words, text):
            start = text.rfind(quote) if last else text.find(quote)
            if start < len(line.text):
                return line.start, start
    return None


def _last(most: int, lines: list[Line]) -> list[Line]:
    return lines[max(len(lines) - most, 0) :]


def _turns(lines: list[Line]) -> int:
    """How often somebody else began to speak. Without names for the voices, every line counts."""
    if not lines:
        return 0
    return 1 + sum(a.speaker is None or a.speaker != b.speaker for a, b in pairwise(lines))
